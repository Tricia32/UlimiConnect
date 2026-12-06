"""Payments services."""
import logging
import hashlib
from importlib import import_module
from datetime import date, datetime

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

log_audit_event = import_module("utils.audit").log_audit_event
observability = import_module("utils.observability")

from .circuit_breaker import CircuitBreaker
from .models import PaymentRecord
from .webhook_security import verify_provider_signature

logger = logging.getLogger(__name__)


class IdempotencyService:
    RETRYABLE_STATUSES = {
        PaymentRecord.Status.PENDING,
        PaymentRecord.Status.FAILED,
    }

    @staticmethod
    def generate_key(
        source: str | None = None,
        *,
        farmer_id=None,
        amount=None,
        reference: str = "",
        date_value=None,
    ) -> str:
        if source is not None:
            return hashlib.sha256(source.encode()).hexdigest()

        if date_value is None:
            date_value = date.today().isoformat()
        elif hasattr(date_value, "isoformat"):
            date_value = date_value.isoformat()

        return hashlib.sha256(f"{farmer_id}{amount}{reference}{date_value}".encode()).hexdigest()

    @staticmethod
    def _quarter_for(current: datetime | None = None) -> str:
        current = current or timezone.now()
        return f"{current.year}-Q{(current.month - 1) // 3 + 1}"

    @staticmethod
    def _can_resume_initiation(record: PaymentRecord) -> bool:
        return record.status in IdempotencyService.RETRYABLE_STATUSES and not record.provider_reference

    @staticmethod
    def check_or_create(
        idempotency_key: str,
        farmer_id,
        amount,
        channel: str,
        *,
        is_emergency: bool = False,
    ) -> tuple[PaymentRecord, bool]:
        with transaction.atomic():
            existing = PaymentRecord.objects.select_for_update().filter(idempotency_key=idempotency_key).first()
            if existing:
                if IdempotencyService._can_resume_initiation(existing):
                    logger.info(
                        "Idempotent retry: key=%s resuming payment initiation for %s",
                        idempotency_key,
                        existing.id,
                    )
                    return existing, True
                logger.info("Idempotent replay: key=%s returning existing payment %s", idempotency_key, existing.id)
                return existing, False

            try:
                next_position = (
                    PaymentRecord.objects.select_for_update()
                    .aggregate(max_position=Max("queue_position"))
                    .get("max_position")
                    or 0
                ) + 1
                record = PaymentRecord.objects.create(
                    idempotency_key=idempotency_key,
                    farmer_id=farmer_id,
                    amount=amount,
                    provider=channel,
                    status=PaymentRecord.Status.PENDING,
                    quarter=IdempotencyService._quarter_for(),
                    queue_position=next_position,
                    is_emergency=is_emergency,
                )
            except IntegrityError:
                record = PaymentRecord.objects.select_for_update().get(idempotency_key=idempotency_key)
                logger.info("Idempotent replay: key=%s returning existing payment %s", idempotency_key, record.id)
                return record, False

            return record, True

    @staticmethod
    def get_existing(idempotency_key: str):
        return PaymentRecord.objects.filter(idempotency_key=idempotency_key).first()

    @staticmethod
    def get_or_reuse(idempotency_key: str):
        return IdempotencyService.get_existing(idempotency_key)

    @staticmethod
    def get_latest_by_farmer(farmer_id) -> PaymentRecord | None:
        """Most recent payment for USSD and read-only status screens."""
        return (
            PaymentRecord.objects.filter(farmer_id=farmer_id)
            .order_by("-created_at")
            .first()
        )


class PaymentService:
    BANK_AUTH_THRESHOLD = 10000
    STATUS_PRECEDENCE = {
        PaymentRecord.Status.PENDING: 1,
        PaymentRecord.Status.PROCESSING: 2,
        PaymentRecord.Status.FAILED: 3,
        PaymentRecord.Status.REVERSED: 4,
        PaymentRecord.Status.COMPLETED: 5,
    }

    @staticmethod
    def _webhook_history(record: PaymentRecord) -> list[dict]:
        history = record.metadata.get("webhook_events", [])
        return history if isinstance(history, list) else []

    @staticmethod
    def _append_webhook_event(record: PaymentRecord, *, provider: str, incoming_status: str, applied: bool) -> None:
        history = PaymentService._webhook_history(record)
        history.append(
            {
                "provider": provider,
                "incoming_status": incoming_status,
                "applied": applied,
                "recorded_at": timezone.now().isoformat(),
            }
        )
        record.metadata = {**record.metadata, "webhook_events": history[-10:]}

    @staticmethod
    def _mapped_provider_status(status: str) -> str:
        normalized = (status or "").upper()
        if normalized in {"SUCCESS", "COMPLETED", "SUCCESSFUL"}:
            return PaymentRecord.Status.COMPLETED
        if normalized in {"FAILED", "ERROR"}:
            return PaymentRecord.Status.FAILED
        return PaymentRecord.Status.PROCESSING

    @staticmethod
    def _should_apply_transition(current_status: str, next_status: str) -> bool:
        return PaymentService.STATUS_PRECEDENCE.get(next_status, 0) >= PaymentService.STATUS_PRECEDENCE.get(current_status, 0)

    @staticmethod
    def _normalize_provider(provider: str) -> str:
        if (provider or "").upper() == "LENCO":
            return PaymentRecord.Provider.LIPILA
        return provider

    @staticmethod
    def _get_adapter(provider: str):
        from .adapters.bank import BankTransferAdapter
        from .adapters.lipila import LipilaAdapter

        adapters = {
            PaymentRecord.Provider.LIPILA: LipilaAdapter,
            PaymentRecord.Provider.BANK_TRANSFER: BankTransferAdapter,
        }
        adapter_cls = adapters.get(PaymentService._normalize_provider(provider))
        if adapter_cls is None:
            raise ValueError("Unsupported payment provider")
        return adapter_cls()

    @staticmethod
    def _circuit_for(provider: str) -> CircuitBreaker:
        return CircuitBreaker(name=provider)

    @staticmethod
    def _has_threshold_exemption(*, requires_auth: bool, metadata: dict) -> bool:
        return bool(
            requires_auth
            or metadata.get("tax_exempt")
            or metadata.get("is_tax_exempt")
            or metadata.get("tax_exemption_authorized")
            or metadata.get("tax_exemption_reference")
            or metadata.get("threshold_authorized")
        )

    @staticmethod
    def initiate(
        *,
        farmer,
        amount,
        provider: str,
        initiated_by,
        idempotency_key: str | None = None,
        payment_record: PaymentRecord | None = None,
        requires_auth: bool = False,
        **kwargs,
    ) -> PaymentRecord:
        provider = PaymentService._normalize_provider(provider)
        metadata = kwargs.get("metadata") if isinstance(kwargs.get("metadata"), dict) else {}
        threshold_metadata = {**metadata, **kwargs}

        if (
            float(amount) > PaymentService.BANK_AUTH_THRESHOLD
            and not PaymentService._has_threshold_exemption(
                requires_auth=requires_auth,
                metadata=threshold_metadata,
            )
        ):
            raise ValueError("Payment above K10,000 requires tax exemption or authorization")

        if payment_record is not None:
            record = payment_record
        else:
            if not idempotency_key:
                idempotency_key = IdempotencyService.generate_key(
                    farmer_id=farmer.id,
                    amount=amount,
                    reference=kwargs.get("reference_seed", ""),
                    date_value=date.today(),
                )

            record, created = IdempotencyService.check_or_create(
                idempotency_key,
                farmer.id,
                amount,
                provider,
                is_emergency=bool(kwargs.get("is_emergency", False)),
            )
            if not created:
                observability.record_metric("payments.initiate.reused", 1, provider=provider)
                log_audit_event(
                    "payment_reused",
                    payment_id=record.id,
                    farmer_id=farmer.id,
                    provider=provider,
                    initiated_by_id=getattr(initiated_by, "id", None),
                )
                return record

        record.farmer = farmer
        record.amount = amount
        record.provider = provider
        record.initiated_by = initiated_by
        record.description = kwargs.get("description", record.description)
        record.status = PaymentRecord.Status.PENDING
        record.failure_reason = ""
        metadata = record.metadata if isinstance(record.metadata, dict) else {}
        metadata = {
            **metadata,
            **(kwargs.get("metadata") if isinstance(kwargs.get("metadata"), dict) else {}),
            "payment_method": kwargs.get("payment_method", "mobile_money"),
        }
        if kwargs.get("tax_exemption_reference"):
            metadata["tax_exemption_reference"] = kwargs["tax_exemption_reference"]
        if kwargs.get("tax_exemption_authorized") is not None:
            metadata["tax_exemption_authorized"] = bool(kwargs["tax_exemption_authorized"])
        if kwargs.get("is_tax_exempt") is not None:
            metadata["is_tax_exempt"] = bool(kwargs["is_tax_exempt"])
        record.is_emergency = bool(kwargs.get("is_emergency", record.is_emergency))
        record.metadata = metadata
        record.save(
            update_fields=[
                "farmer",
                "amount",
                "provider",
                "initiated_by",
                "description",
                "status",
                "failure_reason",
                "is_emergency",
                "metadata",
                "updated_at",
            ]
        )

        adapter = PaymentService._get_adapter(provider)
        breaker = PaymentService._circuit_for(provider)
        try:
            result = breaker.call(adapter.send, record, **kwargs)
        except Exception as exc:
            PaymentRecord.objects.filter(pk=record.pk).update(
                status=PaymentRecord.Status.FAILED,
                failure_reason=str(exc),
            )
            raise

        record.provider_reference = result.get("reference", "")
        record.status = PaymentRecord.Status.PENDING
        record.failure_reason = ""
        metadata = record.metadata if isinstance(record.metadata, dict) else {}
        metadata = {**metadata, "provider_response": result}
        record.metadata = metadata
        record.save(update_fields=["provider_reference", "status", "failure_reason", "metadata", "updated_at"])
        observability.record_metric("payments.initiate.created", 1, provider=provider, status=record.status)
        log_audit_event(
            "payment_initiated",
            payment_id=record.id,
            farmer_id=farmer.id,
            amount=amount,
            provider=provider,
            initiated_by_id=getattr(initiated_by, "id", None),
            provider_reference=record.provider_reference,
            quarter=record.quarter,
        )
        return record

    @staticmethod
    def initiate_disbursement(
        *,
        farmer,
        amount,
        initiated_by,
        idempotency_key: str | None = None,
        payment_record: PaymentRecord | None = None,
        disbursement_method: str = "mobile_money",
        **kwargs,
    ) -> PaymentRecord:
        """Initiate a disbursement to a farmer via Lipila.

        Uses the LipilaAdapter in 'disbursements' mode.
        ``disbursement_method`` can be 'mobile_money' (default) or 'bank'.

        If a nominee is supplied, the nominee must be active and allowed to
        collect payments. When multiple payment nominees exist, callers
        must explicitly select one.
        """
        provider = PaymentRecord.Provider.LIPILA

        if payment_record is not None:
            record = payment_record
        else:
            if not idempotency_key:
                idempotency_key = IdempotencyService.generate_key(
                    farmer_id=farmer.id,
                    amount=amount,
                    reference=kwargs.get("reference_seed", "disbursement"),
                    date_value=date.today(),
                )

            record, created = IdempotencyService.check_or_create(idempotency_key, farmer.id, amount, provider)
            if not created:
                observability.record_metric("payments.disbursement.reused", 1, provider=provider)
                log_audit_event(
                    "disbursement_reused",
                    payment_id=record.id,
                    farmer_id=farmer.id,
                    provider=provider,
                    initiated_by_id=getattr(initiated_by, "id", None),
                )
                return record

        # ── Nominee payment routing ──────────────────────────────────
        payment_nominee = None
        try:
            from apps.farmers.models import FarmerNominee

            payment_nominees = FarmerNominee.objects.filter(
                farmer=farmer,
                status=FarmerNominee.Status.ACTIVE,
                can_receive_payment=True,
            )
            nominee_id = kwargs.get("nominee_id")
            if nominee_id:
                payment_nominee = payment_nominees.filter(pk=nominee_id).first()
                if payment_nominee is None:
                    raise ValueError("Selected nominee cannot collect payments for this farmer.")
            else:
                nominee_count = payment_nominees.count()
                if nominee_count > 1:
                    raise ValueError("Multiple payment nominees are active; select the nominee collecting this payment.")
                payment_nominee = payment_nominees.first()
        except ValueError:
            raise
        except Exception:
            payment_nominee = None
        kwargs.pop("nominee_id", None)

        if payment_nominee:
            if disbursement_method == "bank":
                kwargs["bank_account"] = kwargs.get("bank_account") or farmer.nominee_bank_account_number or ""
            else:
                kwargs["phone_number"] = kwargs.get("phone_number") or payment_nominee.phone_number or farmer.nominee_phone_number or ""
            record.collected_by_nominee = True
            record.nominee_nrc = payment_nominee.nrc_number
            kwargs["description"] = kwargs.get("description") or f"Produce payment via nominee {payment_nominee.full_name}"
            logger.info(
                "Disbursement routed to nominee %s (NRC %s) for farmer %s",
                payment_nominee.full_name,
                payment_nominee.nrc_number,
                farmer.farmer_id_display or farmer.id,
            )

        record.farmer = farmer
        record.amount = amount
        record.provider = provider
        record.initiated_by = initiated_by
        record.description = kwargs.get("description", record.description)
        record.status = PaymentRecord.Status.PENDING
        record.failure_reason = ""
        metadata = record.metadata if isinstance(record.metadata, dict) else {}
        metadata = {
            **metadata,
            "disbursement_method": disbursement_method,
            "payment_method": disbursement_method,
        }
        if payment_nominee:
            metadata["nominee_id"] = str(payment_nominee.id)
            metadata["routed_to_nominee"] = True
            metadata["nominee_permissions"] = payment_nominee.permission_summary
        record.metadata = metadata
        update_fields = ["farmer", "amount", "provider", "initiated_by", "description", "status", "failure_reason", "metadata", "updated_at"]
        if payment_nominee:
            update_fields.extend(["collected_by_nominee", "nominee_nrc"])
        record.save(update_fields=update_fields)

        # Use the LipilaAdapter directly in disbursements mode
        from .adapters.lipila import LipilaAdapter

        adapter = LipilaAdapter()
        adapter.mode = "disbursements"

        breaker = PaymentService._circuit_for(provider)
        try:
            result = breaker.call(
                adapter.send,
                record,
                disbursement_method=disbursement_method,
                **kwargs,
            )
        except Exception as exc:
            PaymentRecord.objects.filter(pk=record.pk).update(
                status=PaymentRecord.Status.FAILED,
                failure_reason=str(exc),
            )
            raise

        record.provider_reference = result.get("reference", "")
        record.status = PaymentRecord.Status.PENDING
        record.failure_reason = ""
        metadata = record.metadata if isinstance(record.metadata, dict) else {}
        metadata = {**metadata, "provider_response": result}
        record.metadata = metadata
        record.save(update_fields=["provider_reference", "status", "failure_reason", "metadata", "updated_at"])
        observability.record_metric("payments.disbursement.created", 1, provider=provider, status=record.status)
        log_audit_event(
            "disbursement_initiated",
            payment_id=record.id,
            farmer_id=farmer.id,
            amount=amount,
            provider=provider,
            initiated_by_id=getattr(initiated_by, "id", None),
            provider_reference=record.provider_reference,
            quarter=record.quarter,
            routed_to_nominee=bool(payment_nominee),
        )
        if payment_nominee:
            log_audit_event(
                "farmer_nominee_payment_collection",
                payment_id=record.id,
                farmer_id=farmer.id,
                nominee_id=payment_nominee.id,
                nominee_nrc=payment_nominee.nrc_number,
                initiated_by_id=getattr(initiated_by, "id", None),
            )
        return record

    @staticmethod
    def process_webhook(*, provider: str, payload: dict, raw_body: bytes, signature: str, headers: dict | None = None):
        provider = PaymentService._normalize_provider(provider or PaymentRecord.Provider.LIPILA)
        if not verify_provider_signature(provider, raw_body, signature, headers):
            observability.record_metric("payments.webhook.rejected", 1, provider=provider, reason="invalid_signature")
            return None, 400

        reference = payload.get("referenceId") or payload.get("reference")
        data_obj = payload.get("data")
        if not reference and isinstance(data_obj, dict):
            reference = data_obj.get("referenceId") or data_obj.get("reference")
        status = str(payload.get("status") or "").strip()
        if isinstance(data_obj, dict) and not status:
            status = str(data_obj.get("status") or "").strip()
        if not status:
            event = str(payload.get("event") or "").lower()
            if "successful" in event or event.endswith(".success"):
                status = "SUCCESSFUL"
            elif "fail" in event:
                status = "FAILED"
        status = status.upper()
        if not reference:
            observability.record_metric("payments.webhook.rejected", 1, provider=provider, reason="missing_reference")
            return None, 400

        record = PaymentRecord.objects.filter(provider_reference=reference).first()
        if not record:
            observability.record_metric("payments.webhook.rejected", 1, provider=provider, reason="unknown_reference")
            return None, 404

        next_status = PaymentService._mapped_provider_status(status)
        applied = PaymentService._should_apply_transition(record.status, next_status)
        if applied:
            record.status = next_status

        PaymentService._append_webhook_event(record, provider=provider, incoming_status=status, applied=applied)
        payload_metadata = payload.get("metadata", {}) if isinstance(payload.get("metadata", {}), dict) else {}
        record.metadata = {**record.metadata, **payload_metadata, "lipila_webhook": payload}
        record.save(update_fields=["status", "metadata", "updated_at"])

        if applied and next_status == PaymentRecord.Status.COMPLETED:
            import_module("apps.blockchain.services").ChainLedgerService().create_block_for_payment(record)

        observability.record_metric("payments.webhook.processed", 1, provider=provider, resulting_status=record.status)
        log_audit_event(
            "payment_webhook_processed",
            payment_id=record.id,
            provider=provider,
            provider_reference=reference,
            resulting_status=record.status,
            applied=applied,
        )
        return record, 200

    @staticmethod
    def lipila_checkout_payload(record: PaymentRecord, extra: dict | None = None) -> dict | None:
        """Data for the Lipila checkout flow. Server must verify via lipila/verify or webhook."""
        from django.conf import settings

        if PaymentService._normalize_provider(record.provider) != PaymentRecord.Provider.LIPILA:
            return None
        if (getattr(settings, "LIPILA_MODE", None) or getattr(settings, "LENCO_MODE", "collections") or "collections").lower() != "collections":
            return None
        extra = extra or {}
        farmer = record.farmer
        user = getattr(farmer, "user", None)
        email = (extra.get("payer_email") or (getattr(user, "email", None) if user else None) or "").strip()
        phone = (extra.get("phone_number") or farmer.phone_number or "") or ""
        metadata = record.metadata if isinstance(record.metadata, dict) else {}
        provider_response = metadata.get("provider_response") if isinstance(metadata.get("provider_response"), dict) else {}
        payment_method = metadata.get("payment_method") or provider_response.get("paymentMethod") or "mobile_money"
        out = {
            "reference": record.provider_reference,
            "referenceId": record.provider_reference,
            "amount": str(record.amount),
            "currency": record.currency,
            "paymentMethod": payment_method,
            "paymentType": provider_response.get("paymentType") or ("Card" if payment_method == "card" else "MobileMoney"),
            "status": provider_response.get("status") or record.status,
            "email": email,
            "customer": {
                "firstName": farmer.first_name,
                "lastName": farmer.last_name,
                "phone": str(phone)[:20],
            },
            "channels": ["card", "mobile-money"],
        }
        redirect = (provider_response.get("cardRedirectionUrl") or getattr(settings, "LIPILA_REDIRECT_URL", None) or getattr(settings, "LENCO_REDIRECT_URL", None) or getattr(settings, "FRONTEND_URL", None) or "").strip()
        if redirect:
            out["cardRedirectionUrl"] = redirect
            out["redirectUrl"] = redirect
        if provider_response.get("identifier"):
            out["identifier"] = provider_response.get("identifier")
        if provider_response.get("externalId"):
            out["externalId"] = provider_response.get("externalId")
        return out

    @staticmethod
    def lenco_checkout_payload(record: PaymentRecord, extra: dict | None = None) -> dict | None:
        return PaymentService.lipila_checkout_payload(record, extra)

    @staticmethod
    def verify_lipila_collection(reference: str) -> tuple[PaymentRecord | None, str]:
        """
        Call Lipila collections status (server-side) and update the payment row.
        Returns (record, error_message). error_message is non-empty on failure.
        """
        from .adapters.lipila import LipilaAdapter

        adapter = LipilaAdapter()
        if adapter.mode != "collections":
            return None, "Lipila is not in collections mode."

        try:
            result = adapter.check_status(reference)
        except Exception as exc:
            return None, str(exc)

        st = (result.get("status") or "UNKNOWN").upper()
        metadata = result.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        record = PaymentService.handle_callback(
            reference,
            st,
            {"lipila_status_check": metadata},
        )
        if not record:
            return None, "No payment found for this reference."
        return record, ""

    @staticmethod
    def verify_lenco_collection(reference: str) -> tuple[PaymentRecord | None, str]:
        return PaymentService.verify_lipila_collection(reference)

    @staticmethod
    def verify_lipila_disbursement(reference: str) -> tuple[PaymentRecord | None, str]:
        """Call Lipila disbursements status (server-side) and update the payment row."""
        from .adapters.lipila import LipilaAdapter

        adapter = LipilaAdapter()
        try:
            result = adapter.check_disbursement_status(reference)
        except Exception as exc:
            return None, str(exc)

        st = (result.get("status") or "UNKNOWN").upper()
        metadata = result.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        record = PaymentService.handle_callback(
            reference,
            st,
            {"lipila_disbursement_status": metadata},
        )
        if not record:
            return None, "No disbursement found for this reference."
        return record, ""

    @staticmethod
    def handle_callback(provider_reference: str, status: str, metadata: dict = None):
        record = PaymentRecord.objects.filter(provider_reference=provider_reference).first()
        if not record:
            return None
        if status.upper() in {"COMPLETED", "SUCCESS", "SUCCESSFUL"}:
            record.status = PaymentRecord.Status.COMPLETED
        elif status.upper() in {"FAILED", "ERROR"}:
            record.status = PaymentRecord.Status.FAILED
        else:
            record.status = PaymentRecord.Status.PROCESSING
        if metadata:
            record.metadata = {**record.metadata, **metadata}
        record.save(update_fields=["status", "metadata", "updated_at"])
        if record.status == PaymentRecord.Status.COMPLETED:
            import_module("apps.blockchain.services").ChainLedgerService().create_block_for_payment(record)
        return record
