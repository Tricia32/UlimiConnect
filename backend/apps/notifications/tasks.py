"""Celery tasks for async notification dispatch."""
from celery import shared_task

from .services import EmailService, PushService, SMSService


@shared_task(name="notifications.send_sms")
def send_sms_task(phone_number: str, message: str):
    SMSService.send(phone_number, message)


@shared_task(name="notifications.send_push")
def send_push_task(device_token: str, title: str, body: str):
    PushService.send(device_token, title, body)


@shared_task(name="notifications.send_email")
def send_email_task(to_email: str, subject: str, body: str):
    EmailService.send(to_email, subject, body)
