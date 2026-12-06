"""Notification API views."""
from importlib import import_module
from typing import Any, cast

import json
import time

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from django.http import StreamingHttpResponse
from django.utils import timezone

from apps.authentication.permissions import IsPlatformStaff

from apps.authentication.models import UserPreference
from apps.authentication.serializers import NotificationChannelPreferenceSerializer

from .models import NotificationLog
from .serializers import (
    NotificationLogDetailSerializer,
    NotificationLogListSerializer,
    SendEmailNotificationSerializer,
    SendPushNotificationSerializer,
    SendSMSNotificationSerializer,
)
from .services import EmailService, PushService, SMSService


def recent_notification_logs_for_user(request, limit: int = 25):
    """Same visibility rules as ``NotificationLogViewSet`` queryset."""
    queryset = NotificationLog.objects.all().order_by("-created_at")
    user = request.user
    if getattr(user, "role", None) not in IsPlatformStaff.allowed_roles:
        filters = Q(recipient_phone=getattr(user, "phone_number", ""))
        if getattr(user, "email", ""):
            filters |= Q(recipient_email=user.email)
        queryset = queryset.filter(filters)
    return queryset[:limit]

api_utils = import_module("utils.api")


class NotificationPermissionMixin:
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _platform_staff_permission():
        return getattr(import_module("apps.authentication.permissions"), "IsPlatformStaff")

    @staticmethod
    def _farmer_permission():
        return getattr(import_module("apps.authentication.permissions"), "IsFarmer")

    def get_permissions(self):
        return [IsAuthenticated(), self._platform_staff_permission()()]


class NotificationLogViewSet(NotificationPermissionMixin, viewsets.ReadOnlyModelViewSet):
    queryset = NotificationLog.objects.all()
    serializer_class = NotificationLogDetailSerializer

    def get_permissions(self):
        p = self._platform_staff_permission() | self._farmer_permission()
        return [IsAuthenticated(), p if not callable(p) else p()]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if getattr(user, "role", None) not in self._platform_staff_permission().allowed_roles:
            filters = Q(recipient_phone=getattr(user, "phone_number", ""))
            if getattr(user, "email", ""):
                filters |= Q(recipient_email=user.email)
            queryset = queryset.filter(filters)

        params = self.request.query_params

        if channel := params.get("channel"):
            queryset = queryset.filter(channel__iexact=channel)
        if status_value := params.get("status"):
            queryset = queryset.filter(status__iexact=status_value)
        if phone := params.get("recipient_phone"):
            queryset = queryset.filter(recipient_phone__icontains=phone)
        if email := params.get("recipient_email"):
            queryset = queryset.filter(recipient_email__iexact=email)
        return queryset

    def get_serializer_class(self):
        if self.action == "list":
            return NotificationLogListSerializer
        return NotificationLogDetailSerializer


class SendSMSNotificationView(NotificationPermissionMixin, APIView):
    @extend_schema(request=SendSMSNotificationSerializer, responses={201: NotificationLogDetailSerializer})
    def post(self, request):
        serializer = SendSMSNotificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        log = SMSService.send(
            validated["phone_number"],
            validated["message"],
        )
        return api_utils.data_response(NotificationLogDetailSerializer(log).data, status.HTTP_201_CREATED)


class SendPushNotificationView(NotificationPermissionMixin, APIView):
    @extend_schema(request=SendPushNotificationSerializer, responses={201: NotificationLogDetailSerializer})
    def post(self, request):
        serializer = SendPushNotificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        log = PushService.send(
            validated["device_token"],
            validated["title"],
            validated["body"],
        )
        return api_utils.data_response(NotificationLogDetailSerializer(log).data, status.HTTP_201_CREATED)


class SendEmailNotificationView(NotificationPermissionMixin, APIView):
    @extend_schema(request=SendEmailNotificationSerializer, responses={201: NotificationLogDetailSerializer})
    def post(self, request):
        serializer = SendEmailNotificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        log = EmailService.send(
            validated["to_email"],
            validated["subject"],
            validated["body"],
        )
        return api_utils.data_response(NotificationLogDetailSerializer(log).data, status.HTTP_201_CREATED)


class NotificationPreferencesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        prefs, _c = UserPreference.objects.get_or_create(user=request.user)
        return api_utils.data_response(
            NotificationChannelPreferenceSerializer(prefs).data,
        )

    def patch(self, request):
        prefs, _c = UserPreference.objects.get_or_create(user=request.user)
        ser = NotificationChannelPreferenceSerializer(prefs, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return api_utils.data_response(ser.data)


class NotificationEventStreamView(APIView):
    """SSE: initial backlog of recent logs (same visibility as list), then heartbeats."""

    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        staff = getattr(import_module("apps.authentication.permissions"), "IsPlatformStaff")
        farmer = getattr(import_module("apps.authentication.permissions"), "IsFarmer")
        p = staff | farmer
        return [IsAuthenticated(), p if not callable(p) else p()]

    def get(self, request):
        logs_qs = list(recent_notification_logs_for_user(request, limit=25))
        backlog_payload = {
            "type": "backlog",
            "at": timezone.now().isoformat(),
            "logs": NotificationLogListSerializer(logs_qs, many=True).data,
            "preferences": NotificationChannelPreferenceSerializer(
                UserPreference.objects.get_or_create(user=request.user)[0]
            ).data,
        }

        def generate():
            yield f"event: backlog\ndata: {json.dumps(backlog_payload)}\n\n"
            for seq in range(5):
                pulse = {"type": "heartbeat", "seq": seq, "at": timezone.now().isoformat()}
                yield f"event: heartbeat\ndata: {json.dumps(pulse)}\n\n"
                time.sleep(0.02)

        response = StreamingHttpResponse(generate(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response
