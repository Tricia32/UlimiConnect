"""CropGuard services."""
from importlib import import_module
import logging
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.contrib.gis.geos import Point
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.utils import timezone
from utils.audit import log_audit_event

from .models import CropGuardAdvisory, CropGuardDetection

logger = logging.getLogger(__name__)


class DetectionService:
    @staticmethod
    def _storage():
        return getattr(import_module("config.storage"), "r2_storage")

    @staticmethod
    def _camp_extension_permission():
        return getattr(import_module("apps.authentication.permissions"), "IsCampExtensionOfficer")

    @staticmethod
    def _build_upload_payload(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "upload_url": payload["url"],
            "key": payload["key"],
            "expires_in": payload["expires_in"],
        }

    @staticmethod
    def _submitter_role(submitted_by) -> str:
        if submitted_by.role in {"farmer", "farmer_cooperative_leader", "cooperative_leader"}:
            return CropGuardDetection.SubmittedByRole.FARMER
        return CropGuardDetection.SubmittedByRole.FIELD_OFFICER

    @staticmethod
    def _advisory_for(disease_label: str, severity: str) -> CropGuardAdvisory | None:
        return CropGuardAdvisory.objects.filter(
            disease_label__iexact=disease_label,
            severity=severity,
        ).first()

    @staticmethod
    def _queue_detection_tasks(detection: CropGuardDetection, submitted_by_role: str) -> None:
        tasks_module = import_module("apps.cropguard.tasks")
        check_outbreak_task = getattr(tasks_module, "check_outbreak_task")
        send_farmer_advisory_task = getattr(tasks_module, "send_farmer_advisory_task")

        if submitted_by_role == CropGuardDetection.SubmittedByRole.FARMER:
            send_farmer_advisory_task.delay(str(detection.id))

        if detection.severity in {
            CropGuardDetection.SeverityChoices.HIGH,
            CropGuardDetection.SeverityChoices.CRITICAL,
        }:
            check_outbreak_task.delay(str(detection.id))

    @staticmethod
    def _assert_farmer_access(farmer_id: UUID, requesting_user) -> None:
        if requesting_user.role != "farmer":
            return

        farmer_profile = getattr(requesting_user, "farmer_profile", None)
        if not farmer_profile or str(farmer_profile.id) != str(farmer_id):
            raise PermissionDenied("You can only access your own detections")

    @staticmethod
    def _assert_officer_can_verify(officer) -> None:
        request_stub = type("RequestStub", (), {"user": officer})()
        permission_class = DetectionService._camp_extension_permission()
        if not permission_class().has_permission(request_stub, None):
            raise PermissionDenied("Only field officers can verify submissions")

    @staticmethod
    def get_presigned_upload_url(detection_id: UUID, submitted_by, request=None) -> dict:
        storage = DetectionService._storage()
        key = storage.cropguard_detection_key(detection_id)
        token = None
        if request is not None and storage.uses_local_media_fallback():
            from django.core import signing

            token = signing.dumps({"key": key, "content_type": "image/jpeg"}, salt="direct-media-upload")
        payload = storage.generate_presigned_upload_url(
            key=key,
            content_type="image/jpeg",
            expires_in=300,
            request=request,
            token=token,
        )
        return DetectionService._build_upload_payload(payload)

    @staticmethod
    def create_detection(
        farmer,
        submitted_by,
        image_r2_key: str,
        disease_label: str,
        confidence: Decimal,
        severity: str,
        gps_location: Point | None,
        public_base_url: str | None = None,
    ) -> CropGuardDetection:
        storage = DetectionService._storage()
        image_url = storage.get_public_url(image_r2_key, base_url=public_base_url)
        submitter_role = DetectionService._submitter_role(submitted_by)
        advisory = DetectionService._advisory_for(disease_label, severity)

        detection = CropGuardDetection.objects.create(
            farmer=farmer,
            submitted_by=submitted_by,
            submitted_by_role=submitter_role,
            camp=farmer.camp_extension,
            image_url=image_url,
            image_r2_key=image_r2_key,
            disease_label=disease_label,
            confidence=confidence,
            severity=severity,
            gps_location=gps_location,
            advisory_text=advisory.advisory_text_en if advisory else None,
        )

        DetectionService._queue_detection_tasks(detection, submitter_role)
        log_audit_event(
            "cropguard_detection_created",
            detection_id=detection.id,
            farmer_id=detection.farmer_id,
            submitted_by_id=detection.submitted_by_id,
            submitted_by_role=detection.submitted_by_role,
            severity=detection.severity,
        )

        return detection

    @staticmethod
    def get_farmer_detections(farmer_id: UUID, requesting_user):
        DetectionService._assert_farmer_access(farmer_id, requesting_user)
        return CropGuardDetection.objects.filter(farmer_id=farmer_id).order_by("-created_at")

    @staticmethod
    def verify_farmer_submission(detection_id: UUID, officer) -> CropGuardDetection:
        DetectionService._assert_officer_can_verify(officer)

        detection = CropGuardDetection.objects.get(pk=detection_id)
        detection.is_verified = True
        detection.verified_by = officer
        detection.verified_at = timezone.now()
        detection.save(update_fields=["is_verified", "verified_by", "verified_at"])
        log_audit_event(
            "cropguard_detection_verified",
            detection_id=detection.id,
            farmer_id=detection.farmer_id,
            verified_by_id=getattr(officer, "id", None),
        )
        return detection

    @staticmethod
    def alert_staff(detection_id: UUID, requesting_user) -> CropGuardDetection:
        detection = CropGuardDetection.objects.select_related("farmer__registered_by").get(pk=detection_id)

        farmer_profile = getattr(requesting_user, "farmer_profile", None)
        if not farmer_profile or str(farmer_profile.id) != str(detection.farmer_id):
            raise PermissionDenied("You can only alert staff about your own detections")

        detection.alert_staff = True
        detection.alert_staff_at = timezone.now()
        detection.save(update_fields=["alert_staff", "alert_staff_at"])

        officer = detection.farmer.registered_by
        if officer:
            farmer_name = f"{detection.farmer.first_name} {detection.farmer.last_name}".strip()
            push_title = f"CropGuard Alert from {farmer_name}"
            push_body = (
                f"{farmer_name} reported {detection.disease_label} "
                f"({detection.severity}) in {detection.camp}. "
                f"Confidence: {detection.confidence}. Please review."
            )

            try:
                notification_module = import_module("apps.notifications.services")
                PushService = getattr(notification_module, "PushService")
                EmailService = getattr(notification_module, "EmailService")
                SMSService = getattr(notification_module, "SMSService")

                if getattr(officer, "device_token", None):
                    PushService.send(officer.device_token, push_title, push_body)

                if getattr(officer, "email", None):
                    EmailService.send(officer.email, push_title, push_body)

                if getattr(officer, "phone_number", None):
                    SMSService.send(
                        officer.phone_number,
                        f"CropGuard: {farmer_name} reported {detection.disease_label} "
                        f"({detection.severity}) in {detection.camp}.",
                    )
            except Exception:
                logger.warning("Failed to send alert notifications for detection %s", detection_id, exc_info=True)

        log_audit_event(
            "cropguard_alert_staff",
            detection_id=detection.id,
            farmer_id=detection.farmer_id,
            alerted_officer_id=getattr(officer, "id", None),
        )
        return detection


class OutbreakAlertService:
    OUTBREAK_THRESHOLD = 3

    @staticmethod
    def _recent_queryset():
        seven_days_ago = timezone.now() - timedelta(days=7)
        return CropGuardDetection.objects.filter(created_at__gte=seven_days_ago)

    @staticmethod
    def _authoritative_queryset(queryset):
        return queryset.filter(
            Q(submitted_by_role=CropGuardDetection.SubmittedByRole.FIELD_OFFICER)
            | Q(is_verified=True)
        )

    @staticmethod
    def check_cluster(camp: str, disease_label: str) -> bool:
        count = OutbreakAlertService._authoritative_queryset(OutbreakAlertService._recent_queryset()).filter(
            camp=camp,
            disease_label__iexact=disease_label,
        ).count()

        if count >= OutbreakAlertService.OUTBREAK_THRESHOLD:
            logger.warning("Outbreak declared in camp=%s disease=%s count=%s", camp, disease_label, count)
            return True
        return False

    @staticmethod
    def get_outbreak_map_data(district_id: UUID | None = None) -> list[dict]:
        queryset = OutbreakAlertService._authoritative_queryset(OutbreakAlertService._recent_queryset())
        if district_id is not None:
            queryset = queryset.filter(farmer__district_ref_id=district_id)

        rows = (
            queryset.values("camp", "disease_label")
            .annotate(
                count=Count("id"),
                latest_detection=Max("created_at"),
                severity_max=Max("severity"),
            )
            .order_by("-count")
        )
        outbreaks = list(rows)

        for item in outbreaks:
            sample = queryset.filter(
                camp=item["camp"],
                disease_label__iexact=item["disease_label"],
                gps_location__isnull=False,
            ).order_by("-created_at").first()
            item["gps_location"] = (
                {"lat": sample.gps_location.y, "lng": sample.gps_location.x}
                if sample and sample.gps_location
                else None
            )

        return outbreaks
