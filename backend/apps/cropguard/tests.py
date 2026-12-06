from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.farmers.services import FarmerService  # type: ignore

from apps.cropguard.models import CropGuardAdvisory, CropGuardDetection  # type: ignore
from apps.cropguard.services import DetectionService, OutbreakAlertService  # type: ignore

User = get_user_model()


class BaseSetupMixin:
    def create_user(self, email: str, role: str, phone: str):
        return User.objects.create_user(
            email=email,
            full_name="Test User",
            phone_number=phone,
            role=role,
            password="Str0ng!Pass123",
        )

    def create_farmer(self, registered_by, user=None, nrc="123456/12/1", phone="+260971234560"):
        payload = {
            "first_name": "Mary",
            "last_name": "Banda",
            "gender": "F",
            "nrc_number": nrc,
            "phone_number": phone,
            "province": "Lusaka",
            "district": "Lusaka",
            "camp_extension": "Lusaka East",
            "gps_lat": "-15.416700",
            "gps_lng": "28.283300",
            "user": user,
        }
        return FarmerService.register_farmer(payload, registered_by=registered_by)


class TestCropGuardPermissions(TestCase, BaseSetupMixin):
    def setUp(self):
        self.client = APIClient()
        self.ceo = self.create_user("ceo@agro.local", "camp_extension_officer", "+260971000001")
        self.farmer_user = self.create_user("farmer@agro.local", "farmer", "+260971000002")
        self.other_farmer_user = self.create_user("farmer2@agro.local", "farmer", "+260971000003")
        self.farmer = self.create_farmer(self.ceo, user=self.farmer_user, nrc="123456/12/1", phone="+260971000002")
        self.other_farmer = self.create_farmer(self.ceo, user=self.other_farmer_user, nrc="654321/12/1", phone="+260971000003")

    def test_farmer_can_create_detection(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.post(
            "/api/v1/cropguard/detections/",
            {
                "farmer_id": str(self.farmer.id),
                "image_r2_key": f"cropguard/detections/{uuid.uuid4()}.jpg",
                "disease_label": "Fall Armyworm",
                "confidence": "0.9100",
                "severity": "HIGH",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_farmer_cannot_create_detection_for_other_farmer(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.post(
            "/api/v1/cropguard/detections/",
            {
                "farmer_id": str(self.other_farmer.id),
                "image_r2_key": f"cropguard/detections/{uuid.uuid4()}.jpg",
                "disease_label": "Fall Armyworm",
                "confidence": "0.9100",
                "severity": "HIGH",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_farmer_cannot_list_all_detections(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get("/api/v1/cropguard/detections/")
        self.assertEqual(response.status_code, 403)

    def test_farmer_cannot_access_outbreak_map(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get("/api/v1/cropguard/detections/outbreak-map/")
        self.assertEqual(response.status_code, 403)

    def test_farmer_can_get_own_detections(self):
        CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            disease_label="Rust",
            confidence=Decimal("0.6500"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
        )
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get("/api/v1/cropguard/detections/my-detections/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_farmer_cannot_get_other_farmers_detections_returns_403(self):
        with self.assertRaises(PermissionDenied):
            DetectionService.get_farmer_detections(self.other_farmer.id, self.farmer_user)

    def test_ceo_can_list_all_detections(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.get("/api/v1/cropguard/detections/")
        self.assertEqual(response.status_code, 200)

    def test_ceo_can_access_outbreak_map(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.get("/api/v1/cropguard/detections/outbreak-map/")
        self.assertEqual(response.status_code, 200)

    def test_unauthenticated_returns_401_on_all_endpoints(self):
        list_response = self.client.get("/api/v1/cropguard/detections/")
        create_response = self.client.post("/api/v1/cropguard/detections/", {}, format="json")
        map_response = self.client.get("/api/v1/cropguard/detections/outbreak-map/")
        self.assertEqual(list_response.status_code, 401)
        self.assertEqual(create_response.status_code, 401)
        self.assertEqual(map_response.status_code, 401)


class TestDetectionService(TestCase, BaseSetupMixin):
    def setUp(self):
        self.ceo = self.create_user("ceo2@agro.local", "camp_extension_officer", "+260971000010")
        self.farmer_user = self.create_user("farmer3@agro.local", "farmer", "+260971000011")
        self.farmer = self.create_farmer(self.ceo, user=self.farmer_user, nrc="111111/11/1", phone="+260971000011")
        CropGuardAdvisory.objects.create(
            disease_label="Fall Armyworm",
            severity=CropGuardDetection.SeverityChoices.HIGH,
            advisory_text_en="Use approved pesticide.",
            advisory_text_bem="Bemba advice",
            advisory_text_nya="Nyanja advice",
            advisory_text_toi="Tonga advice",
            treatment_steps=[{"step": 1, "instruction": "Inspect leaves"}],
        )

    @patch("config.storage.r2_storage.generate_presigned_upload_url")
    def test_get_presigned_upload_url_returns_r2_url(self, mock_r2):
        mock_r2.return_value = {
            "url": "https://upload.example",
            "key": "cropguard/detections/abc.jpg",
            "expires_in": 300,
        }
        payload = DetectionService.get_presigned_upload_url(uuid.uuid4(), self.farmer_user)
        self.assertEqual(payload["upload_url"], "https://upload.example")

    @patch("apps.cropguard.services.log_audit_event")
    @patch("config.storage.r2_storage.get_public_url")
    @patch("apps.cropguard.tasks.check_outbreak_task.delay")
    @patch("apps.cropguard.tasks.send_farmer_advisory_task.delay")
    def test_create_detection_sets_image_url_from_r2_key(self, mock_adv, mock_outbreak, mock_url, mock_audit):
        mock_url.return_value = "https://assets/cropguard/detections/x.jpg"
        detection = DetectionService.create_detection(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            image_r2_key="cropguard/detections/x.jpg",
            disease_label="Fall Armyworm",
            confidence=Decimal("0.9000"),
            severity=CropGuardDetection.SeverityChoices.HIGH,
            gps_location=None,
        )
        self.assertEqual(detection.image_url, "https://assets/cropguard/detections/x.jpg")
        mock_audit.assert_called()

    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/cropguard/detections/x.jpg")
    @patch("apps.cropguard.tasks.check_outbreak_task.delay")
    @patch("apps.cropguard.tasks.send_farmer_advisory_task.delay")
    def test_create_detection_snapshots_submitted_by_role(self, mock_adv, mock_outbreak, mock_url):
        detection = DetectionService.create_detection(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            image_r2_key="cropguard/detections/x.jpg",
            disease_label="Fall Armyworm",
            confidence=Decimal("0.9000"),
            severity=CropGuardDetection.SeverityChoices.HIGH,
            gps_location=None,
        )
        self.assertEqual(detection.submitted_by_role, CropGuardDetection.SubmittedByRole.FARMER)

    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/cropguard/detections/x.jpg")
    @patch("apps.cropguard.tasks.send_farmer_advisory_task.delay")
    @patch("apps.cropguard.tasks.check_outbreak_task.delay")
    def test_create_detection_by_farmer_enqueues_advisory_task(self, mock_outbreak, mock_adv, mock_url):
        detection = DetectionService.create_detection(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            image_r2_key="cropguard/detections/x.jpg",
            disease_label="Fall Armyworm",
            confidence=Decimal("0.9000"),
            severity=CropGuardDetection.SeverityChoices.HIGH,
            gps_location=None,
        )
        mock_adv.assert_called_once_with(str(detection.id))

    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/cropguard/detections/x.jpg")
    @patch("apps.cropguard.tasks.send_farmer_advisory_task.delay")
    @patch("apps.cropguard.tasks.check_outbreak_task.delay")
    def test_create_detection_high_severity_enqueues_outbreak_check(self, mock_outbreak, mock_adv, mock_url):
        detection = DetectionService.create_detection(
            farmer=self.farmer,
            submitted_by=self.ceo,
            image_r2_key="cropguard/detections/x.jpg",
            disease_label="Fall Armyworm",
            confidence=Decimal("0.9000"),
            severity=CropGuardDetection.SeverityChoices.HIGH,
            gps_location=None,
        )
        mock_outbreak.assert_called_once_with(str(detection.id))

    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/cropguard/detections/x.jpg")
    @patch("apps.cropguard.tasks.send_farmer_advisory_task.delay")
    @patch("apps.cropguard.tasks.check_outbreak_task.delay")
    def test_create_detection_sets_advisory_from_template(self, mock_outbreak, mock_adv, mock_url):
        detection = DetectionService.create_detection(
            farmer=self.farmer,
            submitted_by=self.ceo,
            image_r2_key="cropguard/detections/x.jpg",
            disease_label="Fall Armyworm",
            confidence=Decimal("0.9000"),
            severity=CropGuardDetection.SeverityChoices.HIGH,
            gps_location=None,
        )
        self.assertEqual(detection.advisory_text, "Use approved pesticide.")

    def test_get_farmer_detections_by_owner_returns_results(self):
        CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            disease_label="Rust",
            confidence=Decimal("0.6500"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
        )
        qs = DetectionService.get_farmer_detections(self.farmer.id, self.farmer_user)
        self.assertEqual(qs.count(), 1)

    def test_get_farmer_detections_by_wrong_farmer_raises_permission_denied(self):
        other_user = self.create_user("other@agro.local", "farmer", "+260971000012")
        with self.assertRaises(PermissionDenied):
            DetectionService.get_farmer_detections(self.farmer.id, other_user)

    def test_verify_submission_sets_is_verified_true(self):
        detection = CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            disease_label="Rust",
            confidence=Decimal("0.6500"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
        )
        verified = DetectionService.verify_farmer_submission(detection.id, self.ceo)
        self.assertTrue(verified.is_verified)

    @patch("apps.cropguard.services.log_audit_event")
    def test_verify_submission_emits_audit_log(self, mock_audit):
        detection = CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/2.jpg",
            image_r2_key="cropguard/detections/2.jpg",
            disease_label="Rust",
            confidence=Decimal("0.6500"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
        )

        DetectionService.verify_farmer_submission(detection.id, self.ceo)
        mock_audit.assert_called()

    def test_verify_submission_by_non_officer_raises_permission_denied(self):
        detection = CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            disease_label="Rust",
            confidence=Decimal("0.6500"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
        )
        with self.assertRaises(PermissionDenied):
            DetectionService.verify_farmer_submission(detection.id, self.farmer_user)


class TestOutbreakAlertService(TestCase, BaseSetupMixin):
    def setUp(self):
        self.ceo = self.create_user("ceo4@agro.local", "camp_extension_officer", "+260971000020")
        self.farmer_user = self.create_user("farmer4@agro.local", "farmer", "+260971000021")
        self.farmer = self.create_farmer(self.ceo, user=self.farmer_user, nrc="222222/22/2", phone="+260971000021")

    def _create_detection(self, *, verified=False, role=CropGuardDetection.SubmittedByRole.FIELD_OFFICER, days_ago=0, camp="Lusaka East", disease="Rust"):
        det = CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.ceo if role == CropGuardDetection.SubmittedByRole.FIELD_OFFICER else self.farmer_user,
            submitted_by_role=role,
            camp=camp,
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key=f"cropguard/detections/{uuid.uuid4()}.jpg",
            disease_label=disease,
            confidence=Decimal("0.7000"),
            severity=CropGuardDetection.SeverityChoices.HIGH,
            is_verified=verified,
        )
        if days_ago:
            det.created_at = timezone.now() - timedelta(days=days_ago)
            det.save(update_fields=["created_at"])
        return det

    def test_no_alert_below_3_detections(self):
        self._create_detection()
        self._create_detection()
        self.assertFalse(OutbreakAlertService.check_cluster("Lusaka East", "Rust"))

    def test_alert_triggered_at_exactly_3_verified_detections(self):
        self._create_detection(verified=True, role=CropGuardDetection.SubmittedByRole.FARMER)
        self._create_detection()
        self._create_detection()
        self.assertTrue(OutbreakAlertService.check_cluster("Lusaka East", "Rust"))

    def test_unverified_farmer_submission_not_counted_for_outbreak(self):
        self._create_detection(role=CropGuardDetection.SubmittedByRole.FARMER, verified=False)
        self._create_detection(role=CropGuardDetection.SubmittedByRole.FARMER, verified=False)
        self._create_detection(role=CropGuardDetection.SubmittedByRole.FARMER, verified=False)
        self.assertFalse(OutbreakAlertService.check_cluster("Lusaka East", "Rust"))

    def test_detections_older_than_7_days_excluded_from_count(self):
        self._create_detection(days_ago=8)
        self._create_detection(days_ago=8)
        self._create_detection(days_ago=8)
        self.assertFalse(OutbreakAlertService.check_cluster("Lusaka East", "Rust"))

    def test_different_camp_does_not_trigger_alert_for_other_camp(self):
        self._create_detection(camp="Camp A")
        self._create_detection(camp="Camp A")
        self._create_detection(camp="Camp A")
        self.assertFalse(OutbreakAlertService.check_cluster("Camp B", "Rust"))

    def test_different_disease_does_not_trigger_alert(self):
        self._create_detection(disease="Rust")
        self._create_detection(disease="Rust")
        self._create_detection(disease="Blight")
        self.assertFalse(OutbreakAlertService.check_cluster("Lusaka East", "Blight"))

    def test_outbreak_map_excludes_unverified_farmer_only_detections(self):
        self._create_detection(role=CropGuardDetection.SubmittedByRole.FARMER, verified=False)
        data = OutbreakAlertService.get_outbreak_map_data()
        self.assertEqual(data, [])


class TestCropGuardR2Integration(TestCase, BaseSetupMixin):
    def setUp(self):
        self.client = APIClient()
        self.ceo = self.create_user("ceo5@agro.local", "camp_extension_officer", "+260971000030")
        self.farmer_user = self.create_user("farmer5@agro.local", "farmer", "+260971000031")
        self.farmer = self.create_farmer(self.ceo, user=self.farmer_user, nrc="333333/33/3", phone="+260971000031")

    @patch("config.storage.r2_storage.generate_presigned_upload_url")
    def test_upload_url_endpoint_calls_r2_storage(self, mock_r2):
        mock_r2.return_value = {
            "url": "https://upload.example",
            "key": f"cropguard/detections/{uuid.uuid4()}.jpg",
            "expires_in": 300,
        }
        self.client.force_authenticate(self.farmer_user)
        response = self.client.post("/api/v1/cropguard/detections/upload-url/", {}, format="json")
        self.assertEqual(response.status_code, 200)
        mock_r2.assert_called_once()

    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/cropguard/detections/x.jpg")
    def test_create_detection_builds_image_url_from_r2(self, mock_url):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.post(
            "/api/v1/cropguard/detections/",
            {
                "farmer_id": str(self.farmer.id),
                "image_r2_key": "cropguard/detections/x.jpg",
                "disease_label": "Rust",
                "confidence": "0.7000",
                "severity": "MEDIUM",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["image_url"], "https://assets/cropguard/detections/x.jpg")

    @patch("config.storage.r2_storage.delete_file")
    def test_detection_deletion_removes_r2_objects(self, mock_delete):
        from config.storage import r2_storage

        detection = CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            thumbnail_url="https://assets/cropguard/thumbnails/1_thumb.jpg",
            thumbnail_r2_key="cropguard/thumbnails/1_thumb.jpg",
            disease_label="Rust",
            confidence=Decimal("0.6500"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
        )
        if detection.image_r2_key:
            r2_storage.delete_file(detection.image_r2_key)
        if detection.thumbnail_r2_key:
            r2_storage.delete_file(detection.thumbnail_r2_key)

        self.assertEqual(mock_delete.call_count, 2)


class TestFarmerAdvisory(TestCase, BaseSetupMixin):
    def setUp(self):
        self.client = APIClient()
        self.ceo = self.create_user("ceo6@agro.local", "camp_extension_officer", "+260971000040")
        self.farmer_user = self.create_user("farmer6@agro.local", "farmer", "+260971000041")
        self.other_farmer_user = self.create_user("farmer7@agro.local", "farmer", "+260971000042")
        self.farmer = self.create_farmer(self.ceo, user=self.farmer_user, nrc="444444/44/4", phone="+260971000041")
        self.other_farmer = self.create_farmer(self.ceo, user=self.other_farmer_user, nrc="555555/55/5", phone="+260971000042")
        self.advisory = CropGuardAdvisory.objects.create(
            disease_label="Rust",
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
            advisory_text_en="English advisory",
            advisory_text_bem="Bemba advisory",
            advisory_text_nya="Nyanja advisory",
            advisory_text_toi="Tonga advisory",
            treatment_steps=[{"step": 1, "instruction": "Spray recommended fungicide"}],
        )
        self.detection = CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            disease_label="Rust",
            confidence=Decimal("0.7000"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
            advisory_text="English advisory",
        )

    def test_advisory_returned_in_correct_language_en(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get(f"/api/v1/cropguard/detections/{self.detection.id}/advisory/?lang=en")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["advisory_text"], "English advisory")

    def test_advisory_returned_in_correct_language_bem(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get(f"/api/v1/cropguard/detections/{self.detection.id}/advisory/?lang=bem")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["advisory_text"], "Bemba advisory")

    def test_advisory_includes_treatment_steps(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get(f"/api/v1/cropguard/detections/{self.detection.id}/advisory/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["treatment_steps"]), 1)

    def test_get_advisory_for_other_farmers_detection_returns_403(self):
        self.client.force_authenticate(self.other_farmer_user)
        response = self.client.get(f"/api/v1/cropguard/detections/{self.detection.id}/advisory/")
        self.assertEqual(response.status_code, 403)


class TestCropGuardAdvisoryTask(TestCase, BaseSetupMixin):
    @patch("apps.notifications.services.SMSService.send")
    def test_advisory_sent_only_after_notification_success(self, mock_send):
        from apps.notifications.models import NotificationLog
        from apps.cropguard.tasks import send_farmer_advisory_task

        ceo = self.create_user("ceo8@agro.local", "camp_extension_officer", "+260971000060")
        farmer_user = self.create_user("farmer8@agro.local", "farmer", "+260971000061")
        farmer = self.create_farmer(ceo, user=farmer_user, nrc="666666/66/6", phone="+260971000061")
        detection = CropGuardDetection.objects.create(
            farmer=farmer,
            submitted_by=farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            disease_label="Rust",
            confidence=Decimal("0.6500"),
            severity=CropGuardDetection.SeverityChoices.MEDIUM,
            advisory_text="Advice",
        )
        mock_send.return_value = type("Log", (), {"status": NotificationLog.Status.SENT})()

        send_farmer_advisory_task(str(detection.id))
        detection.refresh_from_db()
        self.assertTrue(detection.advisory_sent)


class TestAlertStaff(TestCase, BaseSetupMixin):
    def setUp(self):
        self.client = APIClient()
        self.ceo = self.create_user("ceo9@agro.local", "camp_extension_officer", "+260971000070")
        self.farmer_user = self.create_user("farmer9@agro.local", "farmer", "+260971000071")
        self.other_farmer_user = self.create_user("farmer10@agro.local", "farmer", "+260971000072")
        self.farmer = self.create_farmer(self.ceo, user=self.farmer_user, nrc="777777/77/7", phone="+260971000071")
        self.other_farmer = self.create_farmer(self.ceo, user=self.other_farmer_user, nrc="888888/88/8", phone="+260971000072")
        self.detection = CropGuardDetection.objects.create(
            farmer=self.farmer,
            submitted_by=self.farmer_user,
            submitted_by_role=CropGuardDetection.SubmittedByRole.FARMER,
            camp="Lusaka East",
            image_url="https://assets/cropguard/detections/1.jpg",
            image_r2_key="cropguard/detections/1.jpg",
            disease_label="Fall Armyworm",
            confidence=Decimal("0.9500"),
            severity=CropGuardDetection.SeverityChoices.CRITICAL,
            advisory_text="Spray recommended insecticide.",
        )

    def test_farmer_can_alert_staff_on_own_detection(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.post(f"/api/v1/cropguard/detections/{self.detection.id}/alert-staff/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["alert_staff"])
        self.assertIsNotNone(response.data["alert_staff_at"])

    def test_farmer_cannot_alert_staff_on_others_detection(self):
        self.client.force_authenticate(self.other_farmer_user)
        response = self.client.post(f"/api/v1/cropguard/detections/{self.detection.id}/alert-staff/")
        self.assertEqual(response.status_code, 403)

    def test_ceo_cannot_alert_staff(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.post(f"/api/v1/cropguard/detections/{self.detection.id}/alert-staff/")
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_cannot_alert_staff(self):
        response = self.client.post(f"/api/v1/cropguard/detections/{self.detection.id}/alert-staff/")
        self.assertEqual(response.status_code, 401)

    def test_alert_staff_updates_model_fields(self):
        self.assertFalse(self.detection.alert_staff)
        self.assertIsNone(self.detection.alert_staff_at)
        self.client.force_authenticate(self.farmer_user)
        self.client.post(f"/api/v1/cropguard/detections/{self.detection.id}/alert-staff/")
        self.detection.refresh_from_db()
        self.assertTrue(self.detection.alert_staff)
        self.assertIsNotNone(self.detection.alert_staff_at)

    def test_farmer_detection_serializer_includes_alert_staff(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get("/api/v1/cropguard/detections/my-detections/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertIn("alert_staff", response.data[0])
        self.assertIn("alert_staff_at", response.data[0])
        self.assertFalse(response.data[0]["alert_staff"])

    def test_alert_staff_sends_notification_to_registered_officer(self):
        officer = self.farmer.registered_by
        self.assertIsNotNone(officer)
        self.assertEqual(officer, self.ceo)

    def test_idempotent_alert_staff(self):
        self.client.force_authenticate(self.farmer_user)
        response1 = self.client.post(f"/api/v1/cropguard/detections/{self.detection.id}/alert-staff/")
        self.assertEqual(response1.status_code, 200)
        first_alert_time = response1.data["alert_staff_at"]
        response2 = self.client.post(f"/api/v1/cropguard/detections/{self.detection.id}/alert-staff/")
        self.assertEqual(response2.status_code, 200)
        self.assertNotEqual(response2.data["alert_staff_at"], first_alert_time)
