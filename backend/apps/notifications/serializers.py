"""Serializers for notification API endpoints."""
from rest_framework import serializers

from .models import NotificationLog, NotificationTemplate


class NotificationLogListSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationLog
        fields = [
            "id",
            "channel",
            "status",
            "recipient_phone",
            "recipient_email",
            "subject",
            "created_at",
            "sent_at",
        ]


class NotificationLogDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationLog
        fields = [
            "id",
            "recipient_phone",
            "recipient_email",
            "channel",
            "subject",
            "body",
            "status",
            "provider_response",
            "retry_count",
            "created_at",
            "sent_at",
        ]


class SendSMSNotificationSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=15)
    message = serializers.CharField()


class SendPushNotificationSerializer(serializers.Serializer):
    device_token = serializers.CharField(max_length=512)
    title = serializers.CharField(max_length=200)
    body = serializers.CharField()


class SendEmailNotificationSerializer(serializers.Serializer):
    to_email = serializers.EmailField()
    subject = serializers.CharField(max_length=200)
    body = serializers.CharField()


class NotificationTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationTemplate
        fields = [
            "id",
            "code",
            "name",
            "channel",
            "template",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "code", "name", "channel", "created_at", "updated_at"]
