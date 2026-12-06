from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APIClient

from apps.farmers.models import Farmer
from apps.marketplace.models import ProduceListing
from apps.marketplace.services import ListingService
from apps.payments.models import PaymentRecord

from apps.blockchain.models import BlockchainBlock
from apps.blockchain.services import ChainLedgerService, MerkleAnchorService

User = get_user_model()


class BlockchainBaseTestCase(TestCase):
    def setUp(self):
        # Platform staff account that may write blocks.
        self.user = User.objects.create_user(
            email="chain@example.com",
            phone_number="+260970000001",
            password="Test1234",
            full_name="Chain Moderator",
            role="moderator",
        )
        self.farmer_user = User.objects.create_user(
            email="chain-farmer@example.com",
            phone_number="+260970000098",
            password="Test1234",
            full_name="Chain Farmer",
            role="farmer",
        )
        self.farmer = Farmer.objects.create(
            user=self.farmer_user,
            first_name="Chain",
            last_name="Farmer",
            nrc_number="666666/66/1",
            gender="M",
            province="Lusaka",
            district="Lusaka",
            phone_number="+260970000098",
            is_verified=True,
        )

    def create_payment(self, *, status=PaymentRecord.Status.COMPLETED, key="payment-key-1", listing=None):
        return PaymentRecord.objects.create(
            idempotency_key=key,
            listing=listing,
            farmer=self.farmer,
            amount=100,
            provider=PaymentRecord.Provider.LIPILA,
            status=status,
            provider_reference=f"provider-{key}",
            quarter="2026-Q1",
        )

    def create_listing(self, **overrides):
        """Post a produce listing for the verified farmer through the marketplace service."""
        fields = {
            "produce_name": "Maize",
            "quantity": "10",
            "unit": ProduceListing.Unit.BAG_50KG,
            "price_zmw": "350.00",
            "contact_consent": True,
        }
        fields.update(overrides)
        return ListingService.create_listing(farmer=self.farmer, **fields)


class TestChainLedgerService(BlockchainBaseTestCase):
    def test_first_block_uses_zero_prev_hash(self):
        payment = self.create_payment()

        block = ChainLedgerService().create_block(payment)

        self.assertEqual(block.prev_hash, ChainLedgerService.ZERO_HASH)
        self.assertEqual(block.index, 1)
        payment.refresh_from_db()
        self.assertEqual(payment.chain_block_index, 1)

    def test_each_block_references_previous_block_hash(self):
        first_payment = self.create_payment(key="payment-key-1")
        second_payment = self.create_payment(key="payment-key-2")

        first_block = ChainLedgerService().create_block(first_payment)
        second_block = ChainLedgerService().create_block(second_payment)

        self.assertEqual(second_block.prev_hash, first_block.block_hash)
        self.assertEqual(second_block.index, first_block.index + 1)

    def test_create_block_idempotent_for_same_payment(self):
        payment = self.create_payment()

        block_one = ChainLedgerService().create_block_for_payment(payment)
        block_two = ChainLedgerService().create_block_for_payment(payment)

        self.assertEqual(block_one.id, block_two.id)
        self.assertEqual(BlockchainBlock.objects.filter(payment_id=payment.id).count(), 1)

    def test_verify_payment_returns_true_for_intact_block(self):
        payment = self.create_payment()
        block = ChainLedgerService().create_block(payment)

        result = ChainLedgerService().verify_payment(payment.id)

        self.assertTrue(result["verified"])
        self.assertEqual(result["block_index"], block.index)
        self.assertIsNone(result["tamper_detail"])

    def test_verify_chain_detects_tampered_block(self):
        first_payment = self.create_payment(key="payment-key-1")
        second_payment = self.create_payment(key="payment-key-2")
        ChainLedgerService().create_block(first_payment)
        second_block = ChainLedgerService().create_block(second_payment)
        second_block.block_hash = "0" * 64
        second_block.save(update_fields=["block_hash"])

        result = ChainLedgerService().verify_chain_integrity()

        self.assertFalse(result["verified"])
        self.assertEqual(result["first_broken_index"], second_block.index)

    def test_non_completed_payment_cannot_create_block(self):
        payment = self.create_payment(status=PaymentRecord.Status.PENDING)

        with self.assertRaisesMessage(ValueError, "Only completed payments can be written to ChainLedger."):
            ChainLedgerService().create_block(payment)

    def test_hashed_payload_carries_listing_reference(self):
        listing = self.create_listing()
        linked_payment = self.create_payment(key="payment-key-1", listing=listing)
        standalone_payment = self.create_payment(key="payment-key-2")

        payload = ChainLedgerService._payment_payload(linked_payment)

        self.assertEqual(payload["listing_reference"], listing.reference_code)
        self.assertEqual(
            set(payload),
            {
                "amount_zmw",
                "completed_at",
                "farmer_id",
                "id",
                "initiated_at",
                "listing_reference",
                "payment_channel",
                "reference",
                "status",
            },
        )
        self.assertIsNone(ChainLedgerService._payment_payload(standalone_payment)["listing_reference"])

    def test_verify_payment_detects_listing_swapped_after_block_creation(self):
        listing = self.create_listing()
        other_listing = self.create_listing(produce_name="Groundnuts")
        payment = self.create_payment(listing=listing)
        ChainLedgerService().create_block(payment)
        self.assertTrue(ChainLedgerService().verify_payment(payment.id)["verified"])

        PaymentRecord.objects.filter(pk=payment.pk).update(listing=other_listing)
        result = ChainLedgerService().verify_payment(payment.id)

        self.assertFalse(result["verified"])
        self.assertIn("Payload hash mismatch", result["tamper_detail"])


class TestMerkleAnchorService(TestCase):
    def test_merkle_root_single_block(self):
        root = MerkleAnchorService.compute_merkle_root(["abc"])
        self.assertEqual(root, "abc")

    def test_merkle_root_four_blocks(self):
        root = MerkleAnchorService.compute_merkle_root(["a", "b", "c", "d"])
        self.assertEqual(len(root), 64)

    @override_settings(
        BLOCKCHAIN_RPC_URL="https://polygon-rpc.com",
        BLOCKCHAIN_CHAIN_ID=137,
        BLOCKCHAIN_GAS_LIMIT=21064,
        BLOCKCHAIN_ACCOUNT_ADDRESS="0x1111111111111111111111111111111111111111",
        BLOCKCHAIN_PRIVATE_KEY="0xprivate",
    )
    @patch("apps.blockchain.services.Web3")
    def test_anchor_calls_polygon_stores_tx_hash(self, mock_web3):
        web3_instance = Mock()
        web3_instance.is_connected.return_value = True
        web3_instance.to_checksum_address.return_value = "0x1111111111111111111111111111111111111111"
        web3_instance.eth.get_transaction_count.return_value = 7
        web3_instance.eth.gas_price = 100
        web3_instance.eth.account.from_key.return_value = Mock(address="0x1111111111111111111111111111111111111111")
        web3_instance.eth.account.sign_transaction.return_value = Mock(raw_transaction=b"signed")
        web3_instance.eth.send_raw_transaction.return_value = b"\xab\xc1#"
        web3_instance.to_hex.return_value = "0xabc123"
        mock_web3.return_value = web3_instance
        mock_web3.HTTPProvider.return_value = Mock()

        block = MerkleAnchorService.anchor(["hash1", "hash2"])

        self.assertEqual(block.polygon_tx_hash, "0xabc123")


class TestBlockchainAPI(BlockchainBaseTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.completed_payment = self.create_payment(key="api-payment-key")
        self.pending_payment = self.create_payment(status=PaymentRecord.Status.PENDING, key="pending-payment-key")

    def test_farmer_cannot_add_block(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.post(
            "/api/v1/blockchain/blocks/add_block/",
            {"payment_id": str(self.completed_payment.id)},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_staff_can_add_block_for_completed_payment(self):
        response = self.client.post(
            "/api/v1/blockchain/blocks/add_block/",
            {"payment_id": str(self.completed_payment.id)},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["payment_id"], str(self.completed_payment.id))

    def test_add_block_rejects_non_completed_payment(self):
        response = self.client.post(
            "/api/v1/blockchain/blocks/add_block/",
            {"payment_id": str(self.pending_payment.id)},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Only completed payments can be written to ChainLedger.")

    def test_public_verify_reference_reports_listing_reference(self):
        listing = self.create_listing()
        listing_payment = self.create_payment(key="listing-payment-key", listing=listing)
        block = ChainLedgerService().create_block(listing_payment)
        ChainLedgerService().create_block(self.completed_payment)
        self.client.force_authenticate(None)

        response = self.client.get(
            "/api/v1/blockchain/blocks/verify-reference/",
            {"reference": listing_payment.provider_reference},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data),
            {
                "verified",
                "is_valid",
                "block_index",
                "block_hash",
                "payment_id",
                "payment_reference",
                "provider_reference",
                "listing_reference",
                "polygon_tx_hash",
                "tamper_detail",
            },
        )
        self.assertTrue(response.data["verified"])
        self.assertTrue(response.data["is_valid"])
        self.assertEqual(response.data["payment_id"], str(listing_payment.id))
        self.assertEqual(response.data["payment_reference"], "provider-listing-payment-key")
        self.assertEqual(response.data["listing_reference"], listing.reference_code)
        self.assertEqual(response.data["block_hash"], block.block_hash)

        # A payment that settles no listing is still verifiable, here by its idempotency key.
        response = self.client.get(
            "/api/v1/blockchain/blocks/verify-reference/",
            {"reference": self.completed_payment.idempotency_key},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["verified"])
        self.assertEqual(response.data["payment_id"], str(self.completed_payment.id))
        self.assertIsNone(response.data["listing_reference"])

    def test_verify_reference_unknown_reference_returns_404(self):
        self.client.force_authenticate(None)

        response = self.client.get(
            "/api/v1/blockchain/blocks/verify-reference/",
            {"reference": "no-such-reference"},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["detail"], "No ChainLedger payment found for that reference.")
