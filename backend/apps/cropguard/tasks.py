from __future__ import annotations

import logging
from importlib import import_module

from celery import shared_task
from django.utils import timezone

from .models import CropGuardDetection
from .services import OutbreakAlertService

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
    task_soft_time_limit=300,
)
def send_farmer_advisory_task(self, detection_id: str) -> None:
    detection = CropGuardDetection.objects.select_related("farmer").get(pk=detection_id)
    if detection.advisory_sent:
        return

    phone = detection.farmer.phone_number
    logger.info("Sending advisory SMS to %s for detection %s", phone, detection_id)

    notification = import_module("apps.notifications.services").SMSService.send(
        phone,
        detection.advisory_text or "CropGuard advisory available. Please contact your extension officer.",
    )
    notification_status = import_module("apps.notifications.models").NotificationLog.Status
    if notification.status != notification_status.SENT:
        logger.warning("Failed to send advisory SMS for detection %s", detection_id)
        return

    detection.advisory_sent = True
    detection.advisory_sent_at = timezone.now()
    detection.save(update_fields=["advisory_sent", "advisory_sent_at"])


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
    task_soft_time_limit=300,
)
def check_outbreak_task(self, detection_id: str) -> None:
    detection = CropGuardDetection.objects.get(pk=detection_id)
    declared = OutbreakAlertService.check_cluster(
        camp=detection.camp,
        disease_label=detection.disease_label,
    )
    logger.info("Outbreak check for %s -> declared=%s", detection_id, declared)
