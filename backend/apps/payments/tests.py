import json
import time
import uuid
from importlib import import_module
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .circuit_breaker import CircuitBreaker, CircuitState, ExternalServiceUnavailable
from .adapters.lipila import LipilaAdapter

BlockchainBlock = import_module("apps.blockchain.models").BlockchainBlock
Farmer = import_module("apps.farmers.models").Farmer
ProduceListing = import_module("apps.marketplace.models").ProduceListing
ListingService = import_module("apps.marketplace.services").ListingService
PaymentRecord = import_module("apps.payments.models").PaymentRecord
IdempotencyService = import_module("apps.payments.services").IdempotencyService
PaymentService = import_module("apps.payments.services").PaymentService
compute_signature = import_module("apps.payments.webhook_security").compute_signature
verify_lenco_signature = import_module("apps.payments.webhook_security").verify_lenco_signature

from apps.authentication.services import OTPService

User = get_user_model()


class _ResponsesCompat:
    @staticmethod
    def activate(func):
        return func


responses = _ResponsesCompat()


class BasePaymentTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        # Platform staff account that initiates, authorises and rejects payments.
        self.user = User.objects.create_user(
            email="payments@example.com",
            phone_number="+260979000001",
            password="Test1234",
            full_name="Payment Moderator",
            role="moderator",
        )
        self.farmer_user = User.objects.create_user(
            email="payments-payee@example.com",
            phone_number="+260979000003",
            password="Test1234",
            full_name="Payment Tester",
            role="farmer",
        )
        self.farmer = Farmer.objects.create(
            user=self.farmer_user,
            first_name="Payment",
            last_name="Tester",
            nrc_number="999999/99/1",
            gender="M",
            province="Lusaka",
            district="Lusaka",
            phone_number="+260979000003",
            bank_account_number="1234567890",
            is_verified=True,
        )
        self.other_user = User.objects.create_user(
            email="payments-farmer@example.com",
            phone_number="+260979000002",
            password="Test1234",
            full_name="Payment Farmer",
            role="farmer",
        )
        self.other_farmer = Farmer.objects.create(
            user=self.other_user,
            first_name="Other",
            last_name="Farmer",
            nrc_number="888888/88/1",
            gender="F",
            province="Lusaka",
            district="Lusaka",
            phone_number="+260979000002",
            is_verified=True,
        )

    def create_listing(self, farmer, **overrides):
        """Post a produce listing for a verified farmer through the marketplace service."""
        fields = {
            "produce_name": "Maize",
            "quantity": "10",
            "unit": ProduceListing.Unit.BAG_50KG,
            "price_zmw": "350.00",
            "contact_consent": True,
        }
        fields.update(overrides)
        return ListingService.create_listing(farmer=farmer, **fields)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class TestCircuitBreaker(TestCase):
    def test_closed_allows_calls(self):
        breaker = CircuitBreaker(name="lenco-test-closed")
        self.assertEqual(breaker.state, CircuitState.CLOSED)
        self.assertEqual(breaker.call(lambda: "ok"), "ok")

    def test_opens_after_threshold(self):
        breaker = CircuitBreaker(name="lenco-test-open", failure_threshold=2, recovery_timeout=20)
        for _ in range(2):
            with self.assertRaises(ValueError):
                breaker.call(lambda: (_ for _ in ()).throw(ValueError("boom")))
        self.assertEqual(breaker.state, CircuitState.OPEN)

    def test_open_raises_external_service_unavailable(self):
        breaker = CircuitBreaker(name="lenco-test-unavailable", failure_threshold=1, recovery_timeout=20)
        with self.assertRaises(ValueError):
            breaker.call(lambda: (_ for _ in ()).throw(ValueError("boom")))
        with self.assertRaises(ExternalServiceUnavailable):
            breaker.call(lambda: "should not run")

    def test_transitions_to_half_open_after_recovery_timeout(self):
        breaker = CircuitBreaker(name="lenco-test-half-open", failure_threshold=1, recovery_timeout=1)
        with self.assertRaises(ValueError):
            breaker.call(lambda: (_ for _ in ()).throw(ValueError("boom")))
        time.sleep(1.05)
        self.assertEqual(breaker.state, CircuitState.HALF_OPEN)

    def test_successful_half_open_closes_circuit(self):
        breaker = CircuitBreaker(name="lenco-test-close-after-half", failure_threshold=1, recovery_timeout=1)
        with self.assertRaises(ValueError):
            breaker.call(lambda: (_ for _ in ()).throw(ValueError("boom")))
        time.sleep(1.05)
        breaker.call(lambda: "recovered")
        self.assertEqual(breaker.state, CircuitState.CLOSED)

    def test_failed_half_open_reopens_circuit(self):
        breaker = CircuitBreaker(name="lenco-test-reopen", failure_threshold=1, recovery_timeout=1)
        with self.assertRaises(ValueError):
            breaker.call(lambda: (_ for _ in ()).throw(ValueError("boom")))
        time.sleep(1.05)
        with self.assertRaises(ValueError):
            breaker.call(lambda: (_ for _ in ()).throw(ValueError("boom-again")))
        self.assertEqual(breaker.state, CircuitState.OPEN)


class TestWebhookSecurity(TestCase):
    def test_valid_lenco_signature_passes(self):
        payload = b'{"reference":"abc"}'
        signature = compute_signature(payload, "secret")
        self.assertTrue(verify_lenco_signature(payload, signature, "secret"))

    def test_invalid_lenco_signature_rejected(self):
        payload = b'{"reference":"abc"}'
        self.assertFalse(verify_lenco_signature(payload, "bad-signature", "secret"))

    def test_tampered_payload_rejected(self):
        payload = b'{"reference":"abc"}'
        signature = compute_signature(payload, "secret")
        tampered = b'{"reference":"xyz"}'
        self.assertFalse(verify_lenco_signature(tampered, signature, "secret"))


class TestIdempotencyService(BasePaymentTestCase):
    def test_same_key_returns_existing_not_duplicate(self):
        key = IdempotencyService.generate_key("a")
        record = PaymentRecord.objects.create(
            idempotency_key=key,
            farmer=self.farmer,
            amount=100,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            quarter="2026-Q1",
        )
        existing = IdempotencyService.get_or_reuse(key)
        self.assertIsNotNone(existing)
        self.assertEqual(existing.id, record.id)

    def test_completed_payment_not_reprocessed(self):
        key = IdempotencyService.generate_key("b")
        PaymentRecord.objects.create(
            idempotency_key=key,
            farmer=self.farmer,
            amount=100,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.COMPLETED,
            quarter="2026-Q1",
        )
        self.assertIsNotNone(IdempotencyService.get_or_reuse(key))

    def test_failed_payment_without_provider_reference_can_resume(self):
        key = IdempotencyService.generate_key("c")
        record = PaymentRecord.objects.create(
            idempotency_key=key,
            farmer=self.farmer,
            amount=100,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.FAILED,
            quarter="2026-Q1",
        )
        existing, created = IdempotencyService.check_or_create(
            key,
            self.farmer.id,
            100,
            PaymentRecord.Provider.LIPILA,
        )

        self.assertTrue(created)
        self.assertEqual(existing.id, record.id)

    def test_check_or_create_returns_existing_record_for_duplicate_key(self):
        key = IdempotencyService.generate_key("duplicate-key")
        record = PaymentRecord.objects.create(
            idempotency_key=key,
            farmer=self.farmer,
            amount=100,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            provider_reference="provider-duplicate-key",
            quarter="2026-Q1",
        )

        existing, created = IdempotencyService.check_or_create(
            key,
            self.farmer.id,
            100,
            PaymentRecord.Provider.LIPILA,
        )

        self.assertFalse(created)
        self.assertEqual(existing.id, record.id)

    def test_failed_payment_with_provider_reference_replays_existing_record(self):
        key = IdempotencyService.generate_key("provider-bound-key")
        record = PaymentRecord.objects.create(
            idempotency_key=key,
            farmer=self.farmer,
            amount=120,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.FAILED,
            provider_reference="provider-bound-ref",
            quarter="2026-Q1",
        )

        existing, created = IdempotencyService.check_or_create(
            key,
            self.farmer.id,
            120,
            PaymentRecord.Provider.LIPILA,
        )

        self.assertFalse(created)
        self.assertEqual(existing.id, record.id)


class TestPaymentService(BasePaymentTestCase):
    @responses.activate
    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_lenco_initiation_creates_pending_record(self, mock_get_adapter):
        mock_get_adapter.return_value.send.return_value = {"reference": "lenco-ref-1"}
        record = PaymentService.initiate(
            farmer=self.farmer,
            amount=250,
            provider=PaymentRecord.Provider.LIPILA,
            initiated_by=self.user,
            reference_seed="seed-1",
        )
        self.assertEqual(record.status, PaymentRecord.Status.PENDING)

    @patch("apps.payments.services.log_audit_event")
    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_payment_initiation_emits_audit_log(self, mock_get_adapter, mock_audit):
        mock_get_adapter.return_value.send.return_value = {"reference": "lenco-ref-audit"}
        PaymentService.initiate(
            farmer=self.farmer,
            amount=250,
            provider=PaymentRecord.Provider.LIPILA,
            initiated_by=self.user,
            reference_seed="seed-audit",
        )
        mock_audit.assert_called()

    def test_bank_transfer_requires_auth_above_threshold(self):
        with self.assertRaises(ValueError):
            PaymentService.initiate(
                farmer=self.farmer,
                amount=15000,
                provider=PaymentRecord.Provider.BANK_TRANSFER,
                initiated_by=self.user,
                reference_seed="seed-2",
            )

    def test_payment_above_tax_threshold_requires_authorization_or_exemption(self):
        with self.assertRaisesMessage(
            ValueError,
            "Payment above K10,000 requires tax exemption or authorization",
        ):
            PaymentService.initiate(
                farmer=self.farmer,
                amount=15000,
                provider=PaymentRecord.Provider.LIPILA,
                initiated_by=self.user,
                reference_seed="tax-threshold-blocked",
            )
        self.assertFalse(PaymentRecord.objects.filter(farmer=self.farmer).exists())

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_tax_exempt_payment_above_threshold_can_be_initiated(self, mock_get_adapter):
        mock_get_adapter.return_value.send.return_value = {"reference": "tax-exempt-ref"}

        record = PaymentService.initiate(
            farmer=self.farmer,
            amount=15000,
            provider=PaymentRecord.Provider.LIPILA,
            initiated_by=self.user,
            reference_seed="tax-threshold-exempt",
            is_tax_exempt=True,
            tax_exemption_reference="TAX-EXEMPT-001",
        )

        self.assertEqual(record.status, PaymentRecord.Status.PENDING)
        self.assertEqual(record.metadata["tax_exemption_reference"], "TAX-EXEMPT-001")
        self.assertTrue(record.metadata["is_tax_exempt"])

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_payment_queue_position_and_emergency_flag_are_recorded(self, mock_get_adapter):
        mock_get_adapter.return_value.send.return_value = {"reference": "queue-ref"}

        first = PaymentService.initiate(
            farmer=self.farmer,
            amount=250,
            provider=PaymentRecord.Provider.LIPILA,
            initiated_by=self.user,
            reference_seed="queue-standard",
        )
        emergency = PaymentService.initiate(
            farmer=self.farmer,
            amount=300,
            provider=PaymentRecord.Provider.LIPILA,
            initiated_by=self.user,
            reference_seed="queue-emergency",
            is_emergency=True,
        )

        self.assertEqual(first.queue_position, 1)
        self.assertEqual(emergency.queue_position, 2)
        self.assertFalse(first.is_emergency)
        self.assertTrue(emergency.is_emergency)

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_failed_initiation_marks_record_failed_for_retry(self, mock_get_adapter):
        mock_get_adapter.return_value.send.side_effect = RuntimeError("gateway timeout")

        with self.assertRaises(RuntimeError):
            PaymentService.initiate(
                farmer=self.farmer,
                amount=250,
                provider=PaymentRecord.Provider.LIPILA,
                initiated_by=self.user,
                idempotency_key="retryable-initiation-key",
            )

        record = PaymentRecord.objects.get(idempotency_key="retryable-initiation-key")
        self.assertEqual(record.status, PaymentRecord.Status.FAILED)
        self.assertEqual(record.failure_reason, "gateway timeout")

    @patch("apps.blockchain.services.ChainLedgerService.create_block_for_payment")
    def test_webhook_updates_status_to_completed(self, mock_chain):
        record = PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("webhook-1"),
            farmer=self.farmer,
            amount=300,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            provider_reference="web-ref-1",
            quarter="2026-Q1",
        )
        payload = {"reference": "web-ref-1", "status": "SUCCESS", "metadata": {}}
        raw = json.dumps(payload).encode()
        signature = compute_signature(raw, "lenco-secret")

        with override_settings(LENCO_WEBHOOK_SECRET="lenco-secret"):
            updated, status_code = PaymentService.process_webhook(
                provider="LENCO", payload=payload, raw_body=raw, signature=signature
            )

        record.refresh_from_db()
        self.assertEqual(status_code, 200)
        self.assertEqual(record.status, PaymentRecord.Status.COMPLETED)
        self.assertIsNotNone(updated)
        self.assertEqual(updated.id, record.id)
        mock_chain.assert_called_once()

    @patch("apps.blockchain.services.ChainLedgerService.create_block_for_payment")
    def test_webhook_triggers_chain_ledger_creation(self, mock_chain):
        PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("webhook-2"),
            farmer=self.farmer,
            amount=350,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            provider_reference="web-ref-2",
            quarter="2026-Q1",
        )
        payload = {"reference": "web-ref-2", "status": "COMPLETED", "metadata": {}}
        raw = json.dumps(payload).encode()
        signature = compute_signature(raw, "lenco-secret")

        with override_settings(LENCO_WEBHOOK_SECRET="lenco-secret"):
            PaymentService.process_webhook(provider="LENCO", payload=payload, raw_body=raw, signature=signature)

        mock_chain.assert_called_once()

    def test_webhook_invalid_signature_returns_400(self):
        payload = {"reference": "missing", "status": "SUCCESS"}
        raw = json.dumps(payload).encode()
        with override_settings(LENCO_WEBHOOK_SECRET="lenco-secret"):
            _, status_code = PaymentService.process_webhook(
            provider="LENCO",
                payload=payload,
                raw_body=raw,
                signature="bad-signature",
            )
        self.assertEqual(status_code, 400)

    @patch("apps.blockchain.services.ChainLedgerService.create_block_for_payment")
    def test_completed_payment_does_not_regress_on_later_processing_webhook(self, mock_chain):
        record = PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("webhook-regress"),
            farmer=self.farmer,
            amount=300,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.COMPLETED,
            provider_reference="web-ref-regress",
            quarter="2026-Q1",
        )
        payload = {"reference": "web-ref-regress", "status": "PROCESSING", "metadata": {}}
        raw = json.dumps(payload).encode()
        signature = compute_signature(raw, "lenco-secret")

        with override_settings(LENCO_WEBHOOK_SECRET="lenco-secret"):
            updated, status_code = PaymentService.process_webhook(
                provider="LENCO", payload=payload, raw_body=raw, signature=signature
            )

        self.assertEqual(status_code, 200)
        self.assertIsNotNone(updated)
        record.refresh_from_db()
        self.assertEqual(record.status, PaymentRecord.Status.COMPLETED)
        mock_chain.assert_not_called()


class TestPaymentAPI(BasePaymentTestCase):
    def test_farmer_only_sees_own_payment_records(self):
        own = PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("own-payment"),
            farmer=self.other_farmer,
            amount=100,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            quarter="2026-Q1",
        )
        PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("other-payment"),
            farmer=self.farmer,
            amount=200,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            quarter="2026-Q1",
        )

        self.client.force_authenticate(self.other_user)
        response = self.client.get("/api/v1/payments/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["id"], str(own.id))

    def test_farmer_cannot_initiate_payment(self):
        self.client.force_authenticate(self.other_user)
        response = self.client.post(
            "/api/v1/payments/initiate/",
            {
                "farmer_id": str(self.other_farmer.id),
                "amount": "100.00",
                "provider": PaymentRecord.Provider.LIPILA,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    @patch("apps.blockchain.services.ChainLedgerService.create_block_for_payment")
    def test_webhook_endpoint_uses_process_webhook_flow(self, mock_chain):
        PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("endpoint-webhook"),
            farmer=self.farmer,
            amount=300,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            provider_reference="endpoint-ref-1",
            quarter="2026-Q1",
        )
        payload = {"reference": "endpoint-ref-1", "status": "SUCCESS", "metadata": {"source": "api"}}
        raw = json.dumps(payload).encode()
        signature = compute_signature(raw, "lenco-secret")

        with override_settings(LENCO_WEBHOOK_SECRET="lenco-secret"):
            response = self.client.generic(
                "POST",
                "/api/v1/payments/webhook/",
                data=raw,
                content_type="application/json",
                HTTP_X_PROVIDER="LENCO",
                HTTP_X_WEBHOOK_SIGNATURE=signature,
            )

        self.assertEqual(response.status_code, 200)
        mock_chain.assert_called_once()

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_payment_api_flow_creates_block_after_webhook(self, mock_get_adapter):
        mock_get_adapter.return_value.send.return_value = {"reference": "lenco-flow-ref-1"}
        self.client.force_authenticate(self.user)

        initiate_response = self.client.post(
            "/api/v1/payments/initiate/",
            {
                "farmer_id": str(self.farmer.id),
                "amount": "100.00",
                "provider": PaymentRecord.Provider.LIPILA,
                "phone_number": self.farmer.phone_number,
                "description": "Season payout",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="payment-api-flow-key",
        )

        self.assertEqual(initiate_response.status_code, 201)
        self.assertIn("X-Response-Time-ms", initiate_response)

        record = PaymentRecord.objects.get(id=initiate_response.data["id"])
        self.assertEqual(record.status, PaymentRecord.Status.PENDING)
        # A listing reference is optional: a payment can stand on its own.
        self.assertIsNone(record.listing_id)
        self.assertIsNone(initiate_response.data["listing"])

        payload = {"reference": record.provider_reference, "status": "SUCCESS", "metadata": {"source": "e2e"}}
        raw = json.dumps(payload).encode()
        signature = compute_signature(raw, "lenco-secret")

        with override_settings(LENCO_WEBHOOK_SECRET="lenco-secret"):
            webhook_response = self.client.generic(
                "POST",
                "/api/v1/payments/webhook/",
                data=raw,
                content_type="application/json",
                HTTP_X_PROVIDER="LENCO",
                HTTP_X_WEBHOOK_SIGNATURE=signature,
            )

        self.assertEqual(webhook_response.status_code, 200)
        self.assertIn("X-Response-Time-ms", webhook_response)

        record.refresh_from_db()
        self.assertEqual(record.status, PaymentRecord.Status.COMPLETED)
        self.assertTrue(BlockchainBlock.objects.filter(payment_id=record.id).exists())

    def test_moderator_can_authorize_pending_payment(self):
        self.client.force_authenticate(self.user)
        record = PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("authorize-payment"),
            farmer=self.farmer,
            amount=300,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            quarter="2026-Q1",
        )

        response = self.client.post(f"/api/v1/payments/{record.id}/authorize/")

        self.assertEqual(response.status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.status, PaymentRecord.Status.COMPLETED)
        self.assertEqual(record.metadata.get("authorised_by_name"), self.user.full_name)
        self.assertTrue(BlockchainBlock.objects.filter(payment_id=record.id).exists())

    def test_moderator_can_reject_pending_payment(self):
        self.client.force_authenticate(self.user)
        record = PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("reject-payment"),
            farmer=self.farmer,
            amount=175,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            quarter="2026-Q1",
        )

        response = self.client.post(
            f"/api/v1/payments/{record.id}/reject/",
            {"reason": "Insufficient supporting documents"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.status, PaymentRecord.Status.FAILED)
        self.assertEqual(record.failure_reason, "Insufficient supporting documents")

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_duplicate_initiate_returns_same_payment(self, mock_get_adapter):
        mock_get_adapter.return_value.send.return_value = {"reference": "idem-ref-1"}
        self.client.force_authenticate(self.user)
        payload = {
            "farmer_id": str(self.farmer.id),
            "amount": "100.00",
            "provider": PaymentRecord.Provider.LIPILA,
            "phone_number": self.farmer.phone_number,
            "description": "Idempotent payout",
        }
        key = "fixed-idempotency-key"
        first_response = self.client.post(
            "/api/v1/payments/initiate/",
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )
        second_response = self.client.post(
            "/api/v1/payments/initiate/",
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )
        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(first_response.data["id"], second_response.data["id"])
        self.assertEqual(PaymentRecord.objects.filter(idempotency_key=key).count(), 1)
        self.assertEqual(second_response["Idempotency-Replayed"], "true")

    def test_missing_idempotency_key_returns_400(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/payments/initiate/",
            {
                "farmer_id": str(self.farmer.id),
                "amount": "100.00",
                "provider": PaymentRecord.Provider.LIPILA,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data,
            {"error": "Idempotency-Key header is required for payment initiation"},
        )

    def test_non_staff_roles_cannot_authorize_or_reject_payment(self):
        record = PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("non-staff-decision"),
            farmer=self.farmer,
            amount=300,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            quarter="2026-Q1",
        )
        officer = User.objects.create_user(
            email="payments-officer@example.com",
            phone_number="+260979000004",
            password="Test1234",
            full_name="Payment Officer",
            role="camp_extension_officer",
        )
        buyer = User.objects.create_user(
            email="payments-buyer@example.com",
            phone_number="+260979000005",
            password="Test1234",
            full_name="Payment Buyer",
            role="buyer",
        )

        # The payee, a field officer and a buyer are all outside platform staff.
        for account in (self.farmer_user, officer, buyer):
            self.client.force_authenticate(account)
            for action in ("authorize", "reject"):
                response = self.client.post(f"/api/v1/payments/{record.id}/{action}/")
                self.assertEqual(response.status_code, 403, f"{account.role} could {action}")

        record.refresh_from_db()
        self.assertEqual(record.status, PaymentRecord.Status.PENDING)
        self.assertFalse(BlockchainBlock.objects.filter(payment_id=record.id).exists())

    def test_system_admin_can_authorize_pending_payment(self):
        admin = User.objects.create_user(
            email="payments-admin@example.com",
            phone_number="+260979000006",
            password="Test1234",
            full_name="Payment Admin",
            role="system_admin",
        )
        record = PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("admin-authorize-payment"),
            farmer=self.farmer,
            amount=300,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            quarter="2026-Q1",
        )

        self.client.force_authenticate(admin)
        response = self.client.post(f"/api/v1/payments/{record.id}/authorize/")

        self.assertEqual(response.status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.status, PaymentRecord.Status.COMPLETED)
        self.assertEqual(record.metadata.get("authorised_by_name"), "Payment Admin")


class TestPaymentListingLink(BasePaymentTestCase):
    """Payments may reference the produce listing they settle; the link is optional but validated."""

    def _payload(self, **overrides):
        payload = {
            "farmer_id": str(self.farmer.id),
            "amount": "3500.00",
            "provider": PaymentRecord.Provider.LIPILA,
            "phone_number": self.farmer.phone_number,
            "description": "Payment for listed maize",
        }
        payload.update(overrides)
        return payload

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_initiate_links_payment_to_farmers_listing(self, mock_get_adapter):
        mock_get_adapter.return_value.send.return_value = {"reference": "listing-pay-ref-1"}
        listing = self.create_listing(self.farmer)
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/v1/payments/initiate/",
            self._payload(listing_id=str(listing.id)),
            format="json",
            HTTP_IDEMPOTENCY_KEY="listing-initiate-key",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(str(response.data["listing"]), str(listing.id))
        record = PaymentRecord.objects.get(idempotency_key="listing-initiate-key")
        self.assertEqual(record.listing_id, listing.id)
        self.assertEqual(record.farmer_id, self.farmer.id)
        self.assertEqual(record.provider_reference, "listing-pay-ref-1")
        self.assertEqual(list(listing.payments.all()), [record])

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_initiate_rejects_unknown_listing(self, mock_get_adapter):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/v1/payments/initiate/",
            self._payload(listing_id=str(uuid.uuid4())),
            format="json",
            HTTP_IDEMPOTENCY_KEY="listing-unknown-key",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Listing not found.")
        self.assertFalse(PaymentRecord.objects.filter(idempotency_key="listing-unknown-key").exists())
        mock_get_adapter.assert_not_called()

    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_initiate_rejects_listing_of_a_different_farmer(self, mock_get_adapter):
        other_listing = self.create_listing(self.other_farmer, produce_name="Groundnuts")
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/v1/payments/initiate/",
            self._payload(listing_id=str(other_listing.id)),
            format="json",
            HTTP_IDEMPOTENCY_KEY="listing-mismatch-key",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Listing belongs to a different farmer.")
        self.assertFalse(PaymentRecord.objects.filter(idempotency_key="listing-mismatch-key").exists())
        self.assertFalse(other_listing.payments.exists())
        mock_get_adapter.assert_not_called()

    def test_initiate_rejects_malformed_listing_id(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/v1/payments/initiate/",
            self._payload(listing_id="UL-NOTAUUID"),
            format="json",
            HTTP_IDEMPOTENCY_KEY="listing-malformed-key",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "VALIDATION_ERROR")
        self.assertIn("listing_id", response.data["error"]["details"])
        self.assertFalse(PaymentRecord.objects.filter(idempotency_key="listing-malformed-key").exists())

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_links_payment_to_farmers_listing(self, mock_adapter_cls):
        mock_adapter_cls.return_value.send.return_value = {"reference": "listing-disburse-ref-1"}
        listing = self.create_listing(self.farmer)
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/v1/payments/disburse/",
            self._payload(listing_id=str(listing.id)),
            format="json",
            HTTP_IDEMPOTENCY_KEY="listing-disburse-key",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(str(response.data["listing"]), str(listing.id))
        record = PaymentRecord.objects.get(idempotency_key="listing-disburse-key")
        self.assertEqual(record.listing_id, listing.id)
        self.assertEqual(record.provider_reference, "listing-disburse-ref-1")

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_rejects_unknown_listing(self, mock_adapter_cls):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/v1/payments/disburse/",
            self._payload(listing_id=str(uuid.uuid4())),
            format="json",
            HTTP_IDEMPOTENCY_KEY="listing-disburse-unknown-key",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Listing not found.")
        self.assertFalse(
            PaymentRecord.objects.filter(idempotency_key="listing-disburse-unknown-key").exists()
        )
        mock_adapter_cls.return_value.send.assert_not_called()

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_rejects_listing_of_a_different_farmer(self, mock_adapter_cls):
        other_listing = self.create_listing(self.other_farmer, produce_name="Groundnuts")
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/v1/payments/disburse/",
            self._payload(listing_id=str(other_listing.id)),
            format="json",
            HTTP_IDEMPOTENCY_KEY="listing-disburse-mismatch-key",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Listing belongs to a different farmer.")
        self.assertFalse(
            PaymentRecord.objects.filter(idempotency_key="listing-disburse-mismatch-key").exists()
        )
        mock_adapter_cls.return_value.send.assert_not_called()


class TestPaymentAuthenticatedIntegrationFlow(BasePaymentTestCase):
    @patch("apps.authentication.views.EmailService.send", return_value=None)
    @patch("apps.payments.services.PaymentService._get_adapter")
    def test_login_initiate_payment_and_process_webhook(self, mock_get_adapter, _mock_email):
        mock_get_adapter.return_value.send.return_value = {"reference": "lenco-auth-flow-ref"}

        self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": self.user.email, "password": "Test1234"},
            format="json",
        )
        otp = OTPService.generate_otp(self.user.phone_number)
        login_response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"identifier": self.user.email, "otp": otp},
            format="json",
        )
        self.assertEqual(login_response.status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_response.data['access']}")
        initiate_response = self.client.post(
            "/api/v1/payments/initiate/",
            {
                "farmer_id": str(self.farmer.id),
                "amount": "250.00",
                "provider": PaymentRecord.Provider.LIPILA,
                "phone_number": self.farmer.phone_number,
                "description": "Authenticated journey",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="payment-auth-flow-key",
        )

        self.assertEqual(initiate_response.status_code, 201)

        record = PaymentRecord.objects.get(id=initiate_response.data["id"])
        payload = {"reference": record.provider_reference, "status": "SUCCESS", "metadata": {"source": "integration"}}
        raw = json.dumps(payload).encode()
        signature = compute_signature(raw, "lenco-secret")

        with override_settings(LENCO_WEBHOOK_SECRET="lenco-secret"):
            webhook_response = self.client.generic(
                "POST",
                "/api/v1/payments/webhook/",
                data=raw,
                content_type="application/json",
                HTTP_X_PROVIDER="LENCO",
                HTTP_X_WEBHOOK_SIGNATURE=signature,
            )

        self.assertEqual(webhook_response.status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.status, PaymentRecord.Status.COMPLETED)


# ── Disbursement Tests ──────────────────────────────────────────────


class TestLipilaAdapterDisbursements(TestCase):
    """Unit tests for LipilaAdapter disbursement (B2C payout) functionality."""

    def test_momo_disbursement_payload_shape(self):
        farmer = Farmer(
            first_name="Test", last_name="Farmer",
            phone_number="+260979000001",
        )
        record = PaymentRecord(
            farmer=farmer, amount=500, currency="ZMW",
            description="Produce payment",
        )
        adapter = LipilaAdapter()
        payload = adapter._momo_disbursement_payload(
            record,
            reference_id="PAYOUT-NDO-2026-00001",
            phone_number="+260979000001",
            description="Produce payment",
        )
        assert payload["referenceId"] == "PAYOUT-NDO-2026-00001"
        assert payload["amount"] == 500.0
        assert payload["currency"] == "ZMW"
        assert payload["accountNumber"] == "+260979000001"
        assert payload["narration"] == "Produce payment"

    def test_bank_disbursement_payload_shape(self):
        farmer = Farmer(
            first_name="Test", last_name="Farmer",
            phone_number="+260979000001",
            bank_account_number="1234567890",
        )
        record = PaymentRecord(
            farmer=farmer, amount=1500, currency="ZMW",
            description="Produce bank payment",
        )
        adapter = LipilaAdapter()
        payload = adapter._bank_disbursement_payload(
            record,
            reference_id="PAYOUT-NDO-2026-00002",
            bank_account="1234567890",
            swift_code="ZNCOZMLU",
            description="Produce bank payment",
        )
        assert payload["referenceId"] == "PAYOUT-NDO-2026-00002"
        assert payload["amount"] == 1500.0
        assert payload["accountNumber"] == "1234567890"
        assert payload["swiftCode"] == "ZNCOZMLU"
        assert payload["firstName"] == "Test"
        assert payload["lastName"] == "Farmer"
        assert payload["accountHolderName"] == "Test Farmer"

    @patch("httpx.post")
    def test_send_disbursement_momo_calls_correct_endpoint(self, mock_post):
        """send() in disbursements mode calls /api/v1/disbursements/mobile-money."""
        farmer = Farmer(
            first_name="Test", last_name="Farmer",
            phone_number="+260979000001",
        )
        record = PaymentRecord(
            farmer=farmer, amount=500, currency="ZMW",
            description="Produce payment",
        )
        mock_response = mock_post.return_value
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = {
            "referenceId": "abc123",
            "status": "Pending",
            "paymentType": "MtnMoney",
            "identifier": "LPLXD-20251001-6965",
        }

        adapter = LipilaAdapter()
        adapter.mode = "disbursements"
        result = adapter.send(
            record,
            disbursement_method="mobile_money",
            phone_number="+260979000001",
            description="Produce payment",
        )

        called_url = mock_post.call_args[0][0] if mock_post.call_args else ""
        assert "/api/v1/disbursements/mobile-money" in called_url
        sent_payload = mock_post.call_args[1]["json"] if mock_post.call_args else {}
        assert sent_payload["accountNumber"] == "+260979000001"
        assert sent_payload["amount"] == 500.0
        assert result["reference"] == "abc123"
        assert result["transaction_type"] == "disbursement"

    @patch("httpx.post")
    def test_send_disbursement_bank_calls_correct_endpoint(self, mock_post):
        """send() in disbursements mode with bank method calls /api/v1/disbursements/bank."""
        farmer = Farmer(
            first_name="Test", last_name="Farmer",
            phone_number="+260979000001",
            bank_account_number="1234567890",
        )
        record = PaymentRecord(
            farmer=farmer, amount=1500, currency="ZMW",
            description="Produce bank payment",
        )
        mock_response = mock_post.return_value
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = {
            "referenceId": "bank-ref-1",
            "status": "Pending",
            "paymentType": "Bank",
            "identifier": "LPLXD-20260101-1234",
        }

        adapter = LipilaAdapter()
        adapter.mode = "disbursements"
        result = adapter.send(
            record,
            disbursement_method="bank",
            bank_account="1234567890",
            swift_code="ZNCOZMLU",
            description="Produce bank payment",
        )

        called_url = mock_post.call_args[0][0] if mock_post.call_args else ""
        assert "/api/v1/disbursements/bank" in called_url
        sent_payload = mock_post.call_args[1]["json"] if mock_post.call_args else {}
        assert sent_payload["swiftCode"] == "ZNCOZMLU"
        assert result["transaction_type"] == "disbursement"

    @patch("httpx.get")
    def test_check_disbursement_status(self, mock_get):
        mock_response = mock_get.return_value
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = {
            "referenceId": "abc123",
            "status": "Successful",
            "paymentType": "MtnMoney",
            "type": "Disbursement",
        }

        adapter = LipilaAdapter()
        result = adapter.check_disbursement_status("abc123")

        assert result["status"] == "SUCCESSFUL"
        assert "/api/v1/disbursements/check-status" in mock_get.call_args[0][0]


class TestPaymentDisbursementService(BasePaymentTestCase):
    """Integration tests for the B2C disbursement service."""

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_initiate_disbursement_creates_pending_record(self, mock_adapter_cls):
        mock_adapter = mock_adapter_cls.return_value
        mock_adapter.send.return_value = {"reference": "disburse-ref-1"}

        record = PaymentService.initiate_disbursement(
            farmer=self.farmer,
            amount=500,
            initiated_by=self.user,
        )

        assert record.status == PaymentRecord.Status.PENDING
        assert record.provider == PaymentRecord.Provider.LIPILA
        assert record.provider_reference == "disburse-ref-1"
        assert record.metadata.get("disbursement_method") == "mobile_money"

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_initiate_disbursement_bank_method(self, mock_adapter_cls):
        mock_adapter = mock_adapter_cls.return_value
        mock_adapter.send.return_value = {"reference": "bank-disburse-ref-1"}

        record = PaymentService.initiate_disbursement(
            farmer=self.farmer,
            amount=1500,
            initiated_by=self.user,
            disbursement_method="bank",
            bank_account="1234567890",
            swift_code="ZNCOZMLU",
        )

        assert record.status == PaymentRecord.Status.PENDING
        assert record.metadata.get("disbursement_method") == "bank"

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_failed_disbursement_marks_record_failed(self, mock_adapter_cls):
        mock_adapter = mock_adapter_cls.return_value
        mock_adapter.send.side_effect = RuntimeError("gateway timeout")

        with self.assertRaises(RuntimeError):
            PaymentService.initiate_disbursement(
                farmer=self.farmer,
                amount=500,
                initiated_by=self.user,
                idempotency_key="disburse-fail-key",
            )

        record = PaymentRecord.objects.get(idempotency_key="disburse-fail-key")
        assert record.status == PaymentRecord.Status.FAILED
        assert record.failure_reason == "gateway timeout"

    def test_disbursement_idempotency(self):
        key = IdempotencyService.generate_key("disburse-idempotent")
        PaymentRecord.objects.create(
            idempotency_key=key,
            farmer=self.farmer,
            amount=500,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            provider_reference="existing-disburse-ref",
            quarter="2026-Q1",
        )
        existing, created = IdempotencyService.check_or_create(
            key, self.farmer.id, 500, PaymentRecord.Provider.LIPILA,
        )
        assert not created
        assert existing.idempotency_key == key


class TestDisbursementAPI(BasePaymentTestCase):
    """API-level tests for the disbursement endpoints."""

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_endpoint_requires_idempotency_key(self, _mock):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/payments/disburse/",
            {
                "farmer_id": str(self.farmer.id),
                "amount": "500.00",
                "provider": PaymentRecord.Provider.LIPILA,
            },
            format="json",
        )
        assert response.status_code == 400
        assert "Idempotency-Key" in response.data["error"]

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_endpoint_creates_record(self, mock_adapter_cls):
        mock_adapter = mock_adapter_cls.return_value
        mock_adapter.send.return_value = {"reference": "api-disburse-ref-1"}

        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/payments/disburse/",
            {
                "farmer_id": str(self.farmer.id),
                "amount": "500.00",
                "provider": PaymentRecord.Provider.LIPILA,
                "phone_number": self.farmer.phone_number,
                "description": "Produce payment",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="api-disburse-key-1",
        )

        assert response.status_code == 201
        assert response.data["status"] == "PENDING"
        assert response.data["provider"] == "LIPILA"
        # A listing reference is optional for disbursements too.
        assert response.data["listing"] is None

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_endpoint_duplicate_returns_200(self, mock_adapter_cls):
        mock_adapter = mock_adapter_cls.return_value
        mock_adapter.send.return_value = {"reference": "api-disburse-ref-2"}

        self.client.force_authenticate(self.user)
        payload = {
            "farmer_id": str(self.farmer.id),
            "amount": "500.00",
            "provider": PaymentRecord.Provider.LIPILA,
            "phone_number": self.farmer.phone_number,
        }
        key = "api-disburse-key-dup"

        first = self.client.post(
            "/api/v1/payments/disburse/",
            payload, format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )
        second = self.client.post(
            "/api/v1/payments/disburse/",
            payload, format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

        assert first.status_code == 201
        assert second.status_code == 200
        assert first.data["id"] == second.data["id"]
        assert second["Idempotency-Replayed"] == "true"
        assert PaymentRecord.objects.filter(idempotency_key=key).count() == 1

    def test_farmer_cannot_disburse(self):
        self.client.force_authenticate(self.other_user)
        response = self.client.post(
            "/api/v1/payments/disburse/",
            {
                "farmer_id": str(self.other_farmer.id),
                "amount": "500.00",
                "provider": PaymentRecord.Provider.LIPILA,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="farmer-disburse-key",
        )
        assert response.status_code == 403

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_endpoint_bank_method(self, mock_adapter_cls):
        mock_adapter = mock_adapter_cls.return_value
        mock_adapter.send.return_value = {"reference": "bank-disburse-api-ref"}

        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/payments/disburse/",
            {
                "farmer_id": str(self.farmer.id),
                "amount": "1500.00",
                "provider": PaymentRecord.Provider.LIPILA,
                "payment_method": "bank",
                "bank_account": "1234567890",
                "description": "Produce bank disbursement",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="bank-disburse-api-key",
        )

        assert response.status_code == 201
        assert response.data["status"] == "PENDING"

    @patch("apps.payments.adapters.lipila.LipilaAdapter")
    def test_disburse_verify_endpoint(self, mock_adapter_cls):
        mock_adapter = mock_adapter_cls.return_value
        mock_adapter.check_disbursement_status.return_value = {
            "status": "SUCCESSFUL",
            "metadata": {},
        }
        PaymentRecord.objects.create(
            idempotency_key=IdempotencyService.generate_key("verify-disburse"),
            farmer=self.farmer,
            amount=500,
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.PENDING,
            provider_reference="verify-disburse-ref",
            quarter="2026-Q1",
        )

        self.client.force_authenticate(self.user)
        response = self.client.get(
            "/api/v1/payments/disburse/verify/",
            {"reference": "verify-disburse-ref"},
        )
        assert response.status_code == 200
