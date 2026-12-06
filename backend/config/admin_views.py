"""System admin aggregation and settings endpoints."""
from __future__ import annotations

import csv
from datetime import timedelta
from importlib import import_module
from io import StringIO

from auditlog.models import LogEntry
from django.conf import settings
from django.db.models import CharField, Count, Sum, Value
from django.db.models.functions import Coalesce, NullIf, TruncDate
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.authentication.permissions import IsSystemAdmin
from apps.marketplace.models import ListingReport, ProduceListing
from apps.market_prices.models import MarketPrice
from apps.notifications.models import NotificationLog, NotificationTemplate
from apps.notifications.serializers import NotificationTemplateSerializer
from apps.payments.models import PaymentRecord

api_utils = import_module("utils.api")


class SystemAdminAPIView(APIView):
    permission_classes = [IsAuthenticated, IsSystemAdmin]


def _recent_activity_payload(limit: int = 10) -> list[dict]:
    return [
        _serialize_log(entry)
        for entry in LogEntry.objects.select_related("actor", "content_type").order_by("-timestamp")[:limit]
    ]


def _registrations_by_province_payload() -> list[dict]:
    farmer_model = import_module("apps.farmers.models").Farmer
    farmers = farmer_model.all_objects.filter(is_deleted=False)
    registrations = list(
        farmers.annotate(
            province_name=Coalesce(
                NullIf("province", Value("")),
                "district_ref__province__name",
                "camp__district__province__name",
                Value("Unknown"),
                output_field=CharField(),
            )
        )
        .values("province_name")
        .annotate(value=Count("id"))
        .order_by("province_name")
    )
    return [{"province": row["province_name"], "value": row["value"]} for row in registrations]


def _payments_daily_payload() -> list[dict]:
    payment_totals = {
        row["day"]: float(row["total"] or 0)
        for row in PaymentRecord.objects.filter(created_at__date__gte=timezone.localdate() - timedelta(days=6))
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(total=Sum("amount"))
    }
    payments_daily = []
    for days_back in range(6, -1, -1):
        day = timezone.localdate() - timedelta(days=days_back)
        payments_daily.append({"day": day.strftime("%a"), "value": payment_totals.get(day, 0)})
    return payments_daily


def _serialize_log(entry: LogEntry) -> dict:
    content_type = getattr(entry, "content_type", None)
    object_type = f"{content_type.app_label}.{content_type.model}" if content_type else "system.log"
    return {
        "id": entry.pk,
        "timestamp": timezone.localtime(entry.timestamp).strftime("%Y-%m-%d %H:%M"),
        "actor": getattr(entry.actor, "full_name", "System"),
        "actor_name": getattr(entry.actor, "full_name", "System"),
        "action": entry.get_action_display().upper(),
        "object": f"{object_type}#{entry.object_pk or entry.object_repr}",
        "object_type": object_type,
        "object_id": entry.object_pk,
        "ip_address": entry.remote_addr,
    }


def _filter_logs(request):
    queryset = LogEntry.objects.select_related("actor", "content_type").all()
    actor = str(request.query_params.get("actor") or "").strip()
    action = str(request.query_params.get("action") or "").strip().lower()
    object_value = str(request.query_params.get("object") or "").strip()

    if actor:
        queryset = queryset.filter(actor__full_name__icontains=actor)
    if action in {"create", "update", "delete", "access"}:
        mapping = {
            "create": LogEntry.Action.CREATE,
            "update": LogEntry.Action.UPDATE,
            "delete": LogEntry.Action.DELETE,
            "access": LogEntry.Action.ACCESS,
        }
        queryset = queryset.filter(action=mapping[action])
    if object_value:
        queryset = queryset.filter(object_repr__icontains=object_value)
    return queryset


def _ensure_notification_templates():
    defaults = {
        "sms": {
            "name": "SMS template",
            "channel": NotificationTemplate.Channel.SMS,
            "template": "Your payment of {amount} has been approved and is being processed.",
        },
        "push": {
            "name": "Push template",
            "channel": NotificationTemplate.Channel.PUSH,
            "template": "A buyer is interested in your {produce_name} listing {reference_code}.",
        },
    }
    templates = {}
    for code, payload in defaults.items():
        template, _ = NotificationTemplate.objects.get_or_create(code=code, defaults=payload)
        templates[code] = template
    return templates


def _current_season_code() -> str:
    """Zambian agricultural season (October to September), e.g. 2026/27."""
    today = timezone.localdate()
    start_year = today.year if today.month >= 10 else today.year - 1
    return f"{start_year}/{str(start_year + 1)[-2:]}"


class AdminDashboardSummaryView(SystemAdminAPIView):
    def get(self, request):
        farmer_model = import_module("apps.farmers.models").Farmer
        farmers = farmer_model.all_objects.filter(is_deleted=False)

        payload = {
            "summary": {
                "totalFarmers": farmers.count(),
                "disbursedAmount": float(
                    PaymentRecord.objects.filter(status=PaymentRecord.Status.COMPLETED).aggregate(total=Sum("amount"))["total"] or 0
                ),
                "activeListings": ProduceListing.open_listings().count(),
                "openListingReports": ListingReport.objects.filter(status=ListingReport.Status.OPEN).count(),
            },
            "registrationsByProvince": _registrations_by_province_payload(),
            "paymentsDaily": _payments_daily_payload(),
            "recentActivity": _recent_activity_payload(),
        }
        return api_utils.data_response(payload)


class AdminDashboardRegistrationsByProvinceView(SystemAdminAPIView):
    def get(self, request):
        return api_utils.data_response(_registrations_by_province_payload())


class AdminDashboardDailyPaymentVolumeView(SystemAdminAPIView):
    def get(self, request):
        return api_utils.data_response(_payments_daily_payload())


class AuditLogListView(SystemAdminAPIView):
    def get(self, request):
        return api_utils.data_response([_serialize_log(entry) for entry in _filter_logs(request)[:200]])


class AuditLogDetailView(SystemAdminAPIView):
    def get(self, request, log_id):
        entry = _filter_logs(request).filter(pk=log_id).first()
        if entry is None:
            return api_utils.detail_response("Audit log entry not found.", status.HTTP_404_NOT_FOUND)
        return api_utils.data_response(_serialize_log(entry))


class AuditLogExportView(SystemAdminAPIView):
    def get(self, request):
        buffer = StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["timestamp", "actor", "action", "object", "ip_address"])
        for entry in _filter_logs(request)[:1000]:
            row = _serialize_log(entry)
            writer.writerow([row["timestamp"], row["actor"], row["action"], row["object"], row["ip_address"] or ""])

        response = HttpResponse(buffer.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="audit-log.csv"'
        return response


class NotificationTemplateListView(SystemAdminAPIView):
    def get(self, request):
        templates = _ensure_notification_templates()
        return api_utils.data_response({key: NotificationTemplateSerializer(value).data for key, value in templates.items()})


class NotificationTemplateDetailView(SystemAdminAPIView):
    def patch(self, request, template_id):
        templates = _ensure_notification_templates()
        template = templates.get(template_id)
        if template is None:
            return api_utils.detail_response("Notification template not found.", status.HTTP_404_NOT_FOUND)
        template.template = str(request.data.get("template") or template.template)
        template.save(update_fields=["template", "updated_at"])
        return api_utils.data_response(NotificationTemplateSerializer(template).data)


class IntegrationHealthView(SystemAdminAPIView):
    def get(self, request):
        recent_failures = NotificationLog.objects.filter(status=NotificationLog.Status.FAILED).count()
        now_label = timezone.localtime().strftime("%Y-%m-%d %H:%M")
        payload = [
            {"name": "Lipila collections", "status": "HEALTHY" if (getattr(settings, "LIPILA_BASE_URL", "") or getattr(settings, "LENCO_BASE_URL", "") or getattr(settings, "LENCO_API_URL", "")) else "DEGRADED", "last_ping": now_label},
            {"name": "Airtel Money", "status": "HEALTHY" if getattr(settings, "PAYMENT_WEBHOOK_SECRET", "") else "DEGRADED", "last_ping": now_label},
            {
                "name": "Africa's Talking",
                "status": "DEGRADED"
                if recent_failures
                else (
                    "HEALTHY"
                    if (
                        getattr(settings, "SMS_GATEWAY_URL", "")
                        or getattr(settings, "AFRICASTALKING_API_KEY", "")
                    )
                    else "DEGRADED"
                ),
                "last_ping": now_label,
            },
            {"name": "Polygon", "status": "HEALTHY" if getattr(settings, "BLOCKCHAIN_RPC_URL", "") else "DEGRADED", "last_ping": now_label},
        ]
        return api_utils.data_response(payload)


class ReferencePriceSettingsView(SystemAdminAPIView):
    def get(self, request):
        latest_by_commodity = {}
        for price in MarketPrice.objects.filter(source=MarketPrice.Source.REFERENCE, is_active=True).order_by("commodity", "-recorded_at"):
            latest_by_commodity.setdefault(price.commodity, price)

        payload = [
            {
                "commodity": price.get_commodity_display(),
                "commodity_code": price.commodity,
                "price_zmw": float(price.price_zmw),
                "unit": price.unit,
                "season": price.season,
            }
            for price in latest_by_commodity.values()
        ]
        return api_utils.data_response(payload)

    def post(self, request):
        commodity = str(request.data.get("commodity_code") or request.data.get("commodity") or "").strip().upper().replace(" ", "_")
        if commodity not in MarketPrice.Commodity.values:
            return api_utils.detail_response("Unsupported commodity.", status.HTTP_400_BAD_REQUEST)

        raw_price = str(request.data.get("price_zmw", request.data.get("value", "0")))
        normalized_price = raw_price.replace("ZMW", "").replace("/ 50kg", "").replace("/50kg", "").strip()
        try:
            price_zmw = float(normalized_price)
        except ValueError:
            return api_utils.detail_response("Provide a valid numeric price.", status.HTTP_400_BAD_REQUEST)

        MarketPrice.objects.filter(source=MarketPrice.Source.REFERENCE, commodity=commodity, is_active=True).update(is_active=False)
        price = MarketPrice.objects.create(
            commodity=commodity,
            source=MarketPrice.Source.REFERENCE,
            price_zmw=price_zmw,
            unit=request.data.get("unit") or MarketPrice.Unit.BAG_50KG,
            season=request.data.get("season") or _current_season_code(),
            province="",
            is_active=True,
        )
        return api_utils.data_response(
            {
                "commodity": price.get_commodity_display(),
                "commodity_code": price.commodity,
                "price_zmw": float(price.price_zmw),
                "unit": price.unit,
                "season": price.season,
            },
            status.HTTP_201_CREATED,
        )