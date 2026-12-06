"""ChainLedger services for Ulimi Connect's tamper-evident payment audit trail."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from decimal import Decimal
from importlib import import_module

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import BlockchainBlock

logger = logging.getLogger(__name__)

log_audit_event = import_module("utils.audit").log_audit_event
observability = import_module("utils.observability")
PaymentRecord = import_module("apps.payments.models").PaymentRecord
User = import_module("apps.authentication.models").User
EmailService = import_module("apps.notifications.services").EmailService

try:
    Web3 = import_module("web3").Web3
except Exception:
    class Web3:  # type: ignore[override]
        def __init__(self, provider=None):
            self.provider = provider

        @staticmethod
        def HTTPProvider(url):
            return url

        def is_connected(self):
            return False


class ChainLedgerService:
    """Creates and verifies hash-chain blocks for completed payments."""

    ZERO_HASH = "0" * 64

    @staticmethod
    def _serialize_decimal(value) -> str | None:
        if value is None:
            return None
        if isinstance(value, Decimal):
            return format(value, "f")
        return str(value)

    @staticmethod
    def _serialize_datetime(value) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return value.isoformat()

    @classmethod
    def _payment_payload(cls, payment) -> dict:
        metadata = getattr(payment, "metadata", {}) if isinstance(getattr(payment, "metadata", {}), dict) else {}

        completed_at = getattr(payment, "completed_at", None)
        metadata_completed_at = metadata.get("completed_at")
        if completed_at is None and metadata_completed_at:
            completed_at = metadata_completed_at
        if completed_at is None and getattr(payment, "status", None) == PaymentRecord.Status.COMPLETED:
            completed_at = getattr(payment, "updated_at", None)

        initiated_at = getattr(payment, "initiated_at", None) or getattr(payment, "created_at", None)
        amount = getattr(payment, "amount_zmw", None)
        if amount is None:
            amount = getattr(payment, "amount", None)
        payment_channel = getattr(payment, "payment_channel", None) or getattr(payment, "provider", None)
        reference = getattr(payment, "reference", None) or getattr(payment, "provider_reference", None)
        listing = getattr(payment, "listing", None)
        listing_reference = getattr(listing, "reference_code", None)

        return {
            "amount_zmw": cls._serialize_decimal(amount),
            "completed_at": cls._serialize_datetime(completed_at),
            "farmer_id": str(payment.farmer_id) if getattr(payment, "farmer_id", None) else None,
            "id": str(payment.id),
            "initiated_at": cls._serialize_datetime(initiated_at),
            "payment_channel": payment_channel,
            "listing_reference": listing_reference,
            "reference": reference or None,
            "status": payment.status,
        }

    @classmethod
    def _compute_payload_hash(cls, payment) -> str:
        payload = json.dumps(cls._payment_payload(payment), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @staticmethod
    def _compute_block_hash(index: int, prev_hash: str, payload_hash: str, timestamp) -> str:
        raw = f"{index}{prev_hash}{payload_hash}{timestamp.isoformat()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _notify_system_administrators(*, payment_id: uuid.UUID, block: BlockchainBlock, detail: str) -> None:
        subject = f"[Ulimi Connect] ChainLedger tamper alert for payment {payment_id}"
        body = (
            "ChainLedger detected a payment audit mismatch.\n\n"
            f"Payment ID: {payment_id}\n"
            f"Block index: {block.index}\n"
            f"Stored payload hash: {block.payload_hash}\n"
            f"Stored block hash: {block.block_hash}\n"
            f"Tamper detail: {detail}\n"
        )

        recipients = User.objects.filter(role="system_admin", is_active=True).exclude(email="")
        for admin_user in recipients:
            EmailService.send(admin_user.email, subject, body)

    def create_block(self, payment_record) -> BlockchainBlock:
        """Create a new payment block and persist its chain index on the payment."""

        for _ in range(3):
            try:
                with transaction.atomic():
                    payment = (
                        PaymentRecord.objects.select_for_update()
                        .select_related("farmer")
                        .get(pk=payment_record.pk)
                    )

                    if payment.status != PaymentRecord.Status.COMPLETED:
                        raise ValueError("Only completed payments can be written to ChainLedger.")

                    if not isinstance(payment.metadata, dict):
                        payment.metadata = {}
                    if not payment.metadata.get("completed_at"):
                        payment.metadata = {
                            **payment.metadata,
                            "completed_at": getattr(payment, "updated_at", None).isoformat() if getattr(payment, "updated_at", None) else timezone.now().isoformat(),
                        }
                        payment.save(update_fields=["metadata", "updated_at"])

                    existing_block = (
                        BlockchainBlock.objects.select_for_update()
                        .filter(payment_id=payment.id)
                        .order_by("index")
                        .first()
                    )
                    if existing_block:
                        if payment.chain_block_index != existing_block.index:
                            payment.chain_block_index = existing_block.index
                            payment.save(update_fields=["chain_block_index", "updated_at"])
                        return existing_block

                    last_block = BlockchainBlock.objects.select_for_update().order_by("-index").first()
                    prev_hash = last_block.block_hash if last_block else self.ZERO_HASH
                    next_index = (last_block.index + 1) if last_block else 1
                    payload_hash = self._compute_payload_hash(payment)

                    placeholder_hash = hashlib.sha256(
                        f"pending:{payment.id}:{next_index}:{payload_hash}".encode("utf-8")
                    ).hexdigest()
                    block = BlockchainBlock.objects.create(
                        index=next_index,
                        payment_id=payment.id,
                        payload_hash=payload_hash,
                        prev_hash=prev_hash,
                        block_hash=placeholder_hash,
                    )
                    block.block_hash = self._compute_block_hash(
                        block.index,
                        block.prev_hash,
                        block.payload_hash,
                        block.timestamp,
                    )
                    block.save(update_fields=["block_hash"])

                    payment.chain_block_index = block.index
                    payment.save(update_fields=["chain_block_index", "updated_at"])

                    log_audit_event(
                        "chainledger_block_created",
                        block_id=str(block.id),
                        block_index=block.index,
                        payment_id=str(payment.id),
                    )
                    observability.record_metric("chainledger.block.created", 1, block_index=block.index)
                    return block
            except IntegrityError:
                continue

        raise RuntimeError("Unable to create blockchain block due to concurrent writes")

    def create_block_for_payment(self, payment_record) -> BlockchainBlock:
        """Backward-compatible alias for older callers."""

        return self.create_block(payment_record)

    def verify_payment(self, payment_id: uuid.UUID) -> dict:
        """Verify a stored block against the current payment record."""

        block = BlockchainBlock.objects.filter(payment_id=payment_id).order_by("index").first()
        if block is None:
            return {
                "verified": False,
                "block_index": None,
                "payment_id": str(payment_id),
                "polygon_tx_hash": None,
                "tamper_detail": "Blockchain block not found for payment.",
            }

        try:
            payment = PaymentRecord.objects.select_related("farmer").get(pk=payment_id)
        except PaymentRecord.DoesNotExist:
            detail = "Payment record not found for blockchain block."
            logger.critical("ChainLedger payment verification failed: %s", detail, extra={"payment_id": str(payment_id)})
            self._notify_system_administrators(payment_id=payment_id, block=block, detail=detail)
            return {
                "verified": False,
                "block_index": block.index,
                "payment_id": str(payment_id),
                "polygon_tx_hash": block.polygon_tx_hash,
                "tamper_detail": detail,
            }

        expected_payload_hash = self._compute_payload_hash(payment)
        expected_block_hash = self._compute_block_hash(block.index, block.prev_hash, block.payload_hash, block.timestamp)

        tamper_reasons = []
        if block.payload_hash != expected_payload_hash:
            tamper_reasons.append("Payload hash mismatch — payment fields may have been altered.")
        if block.block_hash != expected_block_hash:
            tamper_reasons.append("Block hash mismatch — block contents or timestamp may have been altered.")

        tamper_detail = " | ".join(tamper_reasons) if tamper_reasons else None
        verified = tamper_detail is None

        if not verified:
            logger.critical(
                "ChainLedger tamper detected",
                extra={"payment_id": str(payment_id), "block_index": block.index, "tamper_detail": tamper_detail},
            )
            self._notify_system_administrators(payment_id=payment_id, block=block, detail=tamper_detail)

        return {
            "verified": verified,
            "block_index": block.index,
            "payment_id": str(payment_id),
            "polygon_tx_hash": block.polygon_tx_hash,
            "tamper_detail": tamper_detail,
        }

    def verify_chain_integrity(self) -> dict:
        """Verify every block hash and previous-hash pointer in order."""

        blocks = list(BlockchainBlock.objects.order_by("index"))
        previous_hash = self.ZERO_HASH

        for expected_index, block in enumerate(blocks, start=1):
            expected_block_hash = self._compute_block_hash(
                block.index,
                block.prev_hash,
                block.payload_hash,
                block.timestamp,
            )
            if block.index != expected_index:
                return {
                    "verified": False,
                    "total_blocks": len(blocks),
                    "first_broken_index": block.index,
                }
            if block.prev_hash != previous_hash:
                return {
                    "verified": False,
                    "total_blocks": len(blocks),
                    "first_broken_index": block.index,
                }
            if block.block_hash != expected_block_hash:
                return {
                    "verified": False,
                    "total_blocks": len(blocks),
                    "first_broken_index": block.index,
                }
            previous_hash = block.block_hash

        return {
            "verified": True,
            "total_blocks": len(blocks),
            "first_broken_index": None,
        }


class VerificationService:
    """Backward-compatible verification wrapper."""

    @staticmethod
    def verify_chain() -> dict:
        return ChainLedgerService().verify_chain_integrity()


class MerkleAnchorService:
    """Compatibility helper for future Polygon anchoring support."""

    DEFAULT_POLYGON_RPC_URL = "https://polygon-rpc.com"
    ZERO_PAYMENT_ID = uuid.UUID(int=0)

    @staticmethod
    def _hash_pair(left: str, right: str) -> str:
        return hashlib.sha256((left + right).encode("utf-8")).hexdigest()

    @staticmethod
    def _rpc_url() -> str:
        return getattr(settings, "BLOCKCHAIN_RPC_URL", MerkleAnchorService.DEFAULT_POLYGON_RPC_URL)

    @staticmethod
    def _chain_id() -> int:
        return int(getattr(settings, "BLOCKCHAIN_CHAIN_ID", 137))

    @staticmethod
    def _gas_limit() -> int:
        return int(getattr(settings, "BLOCKCHAIN_GAS_LIMIT", 21064))

    @staticmethod
    def _private_key() -> str:
        return getattr(settings, "BLOCKCHAIN_PRIVATE_KEY", "")

    @staticmethod
    def _configured_from_address() -> str:
        return getattr(settings, "BLOCKCHAIN_ACCOUNT_ADDRESS", "")

    @staticmethod
    def compute_merkle_root(hashes: list[str]) -> str:
        if not hashes:
            return hashlib.sha256(b"").hexdigest()
        if len(hashes) == 1:
            return hashes[0]

        nodes = hashes[:]
        while len(nodes) > 1:
            if len(nodes) % 2 == 1:
                nodes.append(nodes[-1])
            nodes = [MerkleAnchorService._hash_pair(nodes[i], nodes[i + 1]) for i in range(0, len(nodes), 2)]
        return nodes[0]

    @classmethod
    def anchor_to_polygon(cls, merkle_root: str) -> str:
        web3 = Web3(Web3.HTTPProvider(cls._rpc_url()))
        if not web3.is_connected():
            raise RuntimeError("Unable to connect to Polygon RPC")

        private_key = cls._private_key()
        if not private_key:
            raise RuntimeError("BLOCKCHAIN_PRIVATE_KEY is not configured")

        account = web3.eth.account.from_key(private_key)
        from_address = cls._configured_from_address() or getattr(account, "address", "")
        if not from_address:
            raise RuntimeError("BLOCKCHAIN_ACCOUNT_ADDRESS is not configured")

        checksum_from = web3.to_checksum_address(from_address)
        nonce = web3.eth.get_transaction_count(checksum_from)
        gas_price = web3.eth.gas_price
        transaction_data = {
            "chainId": cls._chain_id(),
            "from": checksum_from,
            "to": checksum_from,
            "value": 0,
            "nonce": nonce,
            "gas": cls._gas_limit(),
            "gasPrice": gas_price,
            "data": f"0x{merkle_root}",
        }

        signed_transaction = web3.eth.account.sign_transaction(transaction_data, private_key=private_key)
        raw_transaction = getattr(signed_transaction, "raw_transaction", None) or getattr(signed_transaction, "rawTransaction", None)
        if raw_transaction is None:
            raise RuntimeError("Blockchain anchor transaction signing did not return raw bytes")

        tx_hash = web3.eth.send_raw_transaction(raw_transaction)
        return web3.to_hex(tx_hash)

    @classmethod
    def anchor(cls, transaction_hashes: list[str]) -> BlockchainBlock:
        merkle_root = cls.compute_merkle_root(transaction_hashes)
        tx_hash = cls.anchor_to_polygon(merkle_root)

        chain_service = ChainLedgerService()
        for _ in range(3):
            try:
                with transaction.atomic():
                    last_block = BlockchainBlock.objects.select_for_update().order_by("-index").first()
                    prev_hash = last_block.block_hash if last_block else chain_service.ZERO_HASH
                    next_index = (last_block.index + 1) if last_block else 1
                    placeholder_hash = hashlib.sha256(
                        f"anchor:{next_index}:{merkle_root}:{tx_hash}".encode("utf-8")
                    ).hexdigest()
                    block = BlockchainBlock.objects.create(
                        index=next_index,
                        payment_id=cls.ZERO_PAYMENT_ID,
                        payload_hash=merkle_root,
                        prev_hash=prev_hash,
                        block_hash=placeholder_hash,
                        polygon_tx_hash=tx_hash,
                        merkle_root=merkle_root,
                    )
                    block.block_hash = chain_service._compute_block_hash(
                        block.index,
                        block.prev_hash,
                        block.payload_hash,
                        block.timestamp,
                    )
                    block.save(update_fields=["block_hash"])
                    return block
            except IntegrityError:
                continue

        raise RuntimeError("Unable to create anchor block due to concurrent writes")
