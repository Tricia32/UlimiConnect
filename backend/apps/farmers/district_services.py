from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from importlib import import_module

from django.core.cache import cache
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from .models import Farmer


def _point_field_select_supported() -> bool:
    """Plain sqlite3 ORM cannot SELECT PointField; SpatiaLite and PostGIS can."""
    eng = (connection.settings_dict.get("ENGINE") or "").lower()
    return "postgis" in eng or "spatialite" in eng


class DistrictDashboardService:
    FRAUD_ALERT_STATUS_CACHE_TTL = 60 * 60 * 24 * 14
    DISTRICT_SCOPED_ROLES = {
        "camp_extension_officer",
        "moderator",
    }

    YIELD_FACTORS = {
        "maize": Decimal("3.80"),
        "soybean": Decimal("1.70"),
        "groundnuts": Decimal("1.30"),
    }

    @staticmethod
    def _payment_model():
        return import_module("apps.payments.models").PaymentRecord

    @staticmethod
    def _listing_model():
        return import_module("apps.marketplace.models").ProduceListing

    @staticmethod
    def _detection_model():
        return import_module("apps.cropguard.models").CropGuardDetection

    @staticmethod
    def _block_model():
        return import_module("apps.blockchain.models").BlockchainBlock

    @staticmethod
    def _scope_queryset(queryset, user, *, related_prefix: str = ""):
        province = str(getattr(user, "province", "") or "").strip()
        district = str(getattr(user, "district", "") or "").strip()
        camp = str(getattr(user, "camp_extension", "") or "").strip()

        prefix = f"{related_prefix}__" if related_prefix else ""
        if province:
            queryset = queryset.filter(
                Q(**{f"{prefix}camp__district__province__name__iexact": province})
                | Q(**{f"{prefix}province__iexact": province})
            )
        if district:
            queryset = queryset.filter(
                Q(**{f"{prefix}camp__district__name__iexact": district})
                | Q(**{f"{prefix}district_text__iexact": district})
            )
        if camp:
            queryset = queryset.filter(
                Q(**{f"{prefix}camp__name__iexact": camp})
                | Q(**{f"{prefix}camp_extension__iexact": camp})
            )
        return queryset

    @staticmethod
    def farmers_queryset(user):
        queryset = Farmer.objects.select_related("camp__district__province", "cooperative", "registered_by").all()
        if not _point_field_select_supported():
            queryset = queryset.defer("gps_location")
        if getattr(user, "role", "") in DistrictDashboardService.DISTRICT_SCOPED_ROLES:
            queryset = DistrictDashboardService._scope_queryset(queryset, user)
        return queryset

    @staticmethod
    def payments_queryset(user):
        payment_model = DistrictDashboardService._payment_model()
        queryset = payment_model.objects.select_related("farmer", "initiated_by").all()
        if not _point_field_select_supported():
            queryset = queryset.defer("farmer__gps_location")
        if getattr(user, "role", "") in DistrictDashboardService.DISTRICT_SCOPED_ROLES:
            queryset = DistrictDashboardService._scope_queryset(queryset, user, related_prefix="farmer")
        return queryset

    @staticmethod
    def listings_queryset(user):
        listing_model = DistrictDashboardService._listing_model()
        queryset = listing_model.objects.select_related("farmer").prefetch_related("reports").all()
        if not _point_field_select_supported():
            queryset = queryset.defer("farmer__gps_location")
        if getattr(user, "role", "") in DistrictDashboardService.DISTRICT_SCOPED_ROLES:
            queryset = DistrictDashboardService._scope_queryset(queryset, user, related_prefix="farmer")
        return queryset

    @staticmethod
    def detections_queryset(user):
        detection_model = DistrictDashboardService._detection_model()
        queryset = detection_model.objects.select_related("farmer").all()
        if not _point_field_select_supported():
            queryset = queryset.defer("gps_location", "farmer__gps_location")
        if getattr(user, "role", "") in DistrictDashboardService.DISTRICT_SCOPED_ROLES:
            queryset = DistrictDashboardService._scope_queryset(queryset, user, related_prefix="farmer")
        return queryset

    @staticmethod
    def blockchain_queryset(user):
        block_model = DistrictDashboardService._block_model()
        queryset = block_model.objects.order_by("index")
        if getattr(user, "role", "") not in DistrictDashboardService.DISTRICT_SCOPED_ROLES:
            return queryset

        payment_ids = list(DistrictDashboardService.payments_queryset(user).values_list("id", flat=True))
        return queryset.filter(payment_id__in=payment_ids)

    @staticmethod
    def _full_name(farmer) -> str:
        return f"{farmer.first_name} {farmer.last_name}".strip()

    @staticmethod
    def _camp_name(farmer) -> str:
        return getattr(getattr(farmer, "camp", None), "name", "") or farmer.camp_extension or "Unassigned"

    @staticmethod
    def _farmer_lat_lng_pair(farmer) -> tuple[float, float] | None:
        if _point_field_select_supported() and getattr(farmer, "gps_location", None):
            pt = farmer.gps_location
            return (float(pt.y), float(pt.x))
        if farmer.latitude is not None and farmer.longitude is not None:
            return (float(farmer.latitude), float(farmer.longitude))
        return None

    @staticmethod
    def _detection_lat_lng_pair(detection) -> tuple[float, float] | None:
        if _point_field_select_supported() and getattr(detection, "gps_location", None):
            pt = detection.gps_location
            return (float(pt.y), float(pt.x))
        farmer = detection.farmer
        if farmer.latitude is not None and farmer.longitude is not None:
            return (float(farmer.latitude), float(farmer.longitude))
        return None

    @staticmethod
    def _farmer_gps_location_dict(farmer) -> dict | None:
        pair = DistrictDashboardService._farmer_lat_lng_pair(farmer)
        return {"lat": pair[0], "lng": pair[1]} if pair else None

    @staticmethod
    def _gps_label(farmer) -> str:
        pair = DistrictDashboardService._farmer_lat_lng_pair(farmer)
        if pair:
            return f"{pair[0]:.3f}, {pair[1]:.3f}"
        return "—"

    @staticmethod
    def _risk_banner(risk_percent: int) -> str:
        if risk_percent >= 35:
            return "Critical"
        if risk_percent >= 20:
            return "Watchlist"
        return "On Track"

    @staticmethod
    def _severity_class(severity: str) -> str:
        normalized = str(severity or "").upper()
        if normalized == "CRITICAL":
            return "is-danger"
        if normalized == "HIGH":
            return "is-warning"
        return "is-low"

    @staticmethod
    def _payment_timeline(payment) -> list[str]:
        timeline = ["Initiated"]
        if payment.status == payment.Status.PENDING:
            timeline.append("Queued for authorisation")
        elif payment.status == payment.Status.PROCESSING:
            timeline.extend(["Authorised", "Sent to provider"])
        elif payment.status == payment.Status.COMPLETED:
            timeline.extend(["Authorised", "Sent to provider", "Completed"])
        elif payment.status == payment.Status.FAILED:
            timeline.extend(["Queued for authorisation", "Rejected / Failed"])
        elif payment.status == payment.Status.REVERSED:
            timeline.extend(["Completed", "Reversed"])
        return timeline

    @staticmethod
    def _farmer_score(farmer, payments) -> tuple[int, str]:
        if not farmer.is_verified:
            return 0, "Unrated"

        completed_count = sum(1 for payment in payments if payment.farmer_id == farmer.id and payment.status == payment.Status.COMPLETED)
        score = 45
        score += 20
        score += min(int(Decimal(farmer.total_land_hectares or 0) * 4), 20)
        score += min(completed_count * 5, 15)
        score = max(0, min(score, 100))
        if score >= 85:
            return score, "Platinum"
        if score >= 70:
            return score, "Gold"
        if score >= 55:
            return score, "Silver"
        return score, "Bronze"

    @staticmethod
    def _scope_key(user) -> str:
        return ":".join([
            str(getattr(user, "role", "") or "unknown"),
            str(getattr(user, "province", "") or "all"),
            str(getattr(user, "district", "") or "all"),
            str(getattr(user, "camp_extension", "") or "all"),
        ])

    @staticmethod
    def _fraud_alert_status_cache_key(user) -> str:
        return f"district-dashboard:fraud-status:{DistrictDashboardService._scope_key(user)}"

    @staticmethod
    def get_fraud_alert_status_overrides(user) -> dict:
        return cache.get(DistrictDashboardService._fraud_alert_status_cache_key(user), {}) or {}

    @staticmethod
    def set_fraud_alert_status(user, alert_id: str, status_value: str) -> None:
        overrides = DistrictDashboardService.get_fraud_alert_status_overrides(user)
        overrides[str(alert_id)] = status_value
        cache.set(
            DistrictDashboardService._fraud_alert_status_cache_key(user),
            overrides,
            timeout=DistrictDashboardService.FRAUD_ALERT_STATUS_CACHE_TTL,
        )

    @staticmethod
    def build_payload(user) -> dict:
        farmers = list(DistrictDashboardService.farmers_queryset(user).order_by("-created_at"))
        payments = list(DistrictDashboardService.payments_queryset(user).order_by("-created_at"))
        listings = list(DistrictDashboardService.listings_queryset(user).order_by("-created_at"))
        detections = list(DistrictDashboardService.detections_queryset(user).order_by("-created_at"))
        blocks = list(DistrictDashboardService.blockchain_queryset(user))

        block_by_payment_id = {str(block.payment_id): block for block in blocks}
        total_farmers = len(farmers)
        verified_farmers = sum(1 for farmer in farmers if farmer.is_verified)
        pending_verifications = total_farmers - verified_farmers
        pending_payments = [payment for payment in payments if payment.status in {payment.Status.PENDING, payment.Status.PROCESSING}]
        pending_payment_total = sum((Decimal(payment.amount) for payment in pending_payments), Decimal("0"))
        active_listings = sum(1 for listing in listings if listing.status == listing.Status.ACTIVE)
        listings_awaiting_review = sum(
            1
            for listing in listings
            if any(report.status == "OPEN" for report in listing.reports.all())
        )
        high_risk_detections = [
            detection for detection in detections if detection.severity in {detection.SeverityChoices.HIGH, detection.SeverityChoices.CRITICAL}
        ]
        failed_payments = [payment for payment in payments if payment.status == payment.Status.FAILED]

        camp_counts = defaultdict(int)
        for farmer in farmers:
            camp_counts[DistrictDashboardService._camp_name(farmer)] += 1
        camp_registrations = [
            {"camp": camp, "value": value}
            for camp, value in sorted(camp_counts.items(), key=lambda item: (-item[1], item[0]))[:8]
        ]

        listing_breakdown_counts = defaultdict(int)
        for listing in listings:
            listing_breakdown_counts[listing.status] += 1
        listing_breakdown = [
            {"status": status, "value": value}
            for status, value in listing_breakdown_counts.items()
        ]

        now = timezone.now()
        weekly_payments = []
        for index in range(3, -1, -1):
            start = (now - timedelta(days=(index + 1) * 7)).date()
            end = (now - timedelta(days=index * 7)).date()
            value = sum(
                Decimal(payment.amount)
                for payment in payments
                if payment.status == payment.Status.COMPLETED and start <= payment.created_at.date() < end
            )
            weekly_payments.append({"week": f"W{4 - index}", "value": float(value)})

        crop_distribution_counts = defaultdict(int)
        forecast_totals = defaultdict(Decimal)
        for farmer in farmers:
            crop = str(farmer.primary_crop or "Unknown").strip() or "Unknown"
            crop_distribution_counts[crop] += 1
            hectares = Decimal(farmer.total_land_hectares or 0)
            factor = DistrictDashboardService.YIELD_FACTORS.get(crop.lower(), Decimal("2.00"))
            forecast_totals[crop] += hectares * factor

        crop_distribution = [
            {"label": label, "value": value}
            for label, value in sorted(crop_distribution_counts.items(), key=lambda item: (-item[1], item[0]))[:6]
        ]
        forecast_crops = [
            {"crop": crop, "yieldMt": float(total.quantize(Decimal("0.01")))}
            for crop, total in sorted(forecast_totals.items(), key=lambda item: (-item[1], item[0]))[:6]
        ]
        risk_alert_percent = round((len(high_risk_detections) / total_farmers) * 100) if total_farmers else 0

        provider_counts = defaultdict(int)
        for payment in payments:
            provider_counts[payment.get_provider_display()] += 1
        provider_disbursement = [
            {"label": label, "value": value}
            for label, value in sorted(provider_counts.items(), key=lambda item: (-item[1], item[0]))
        ]

        gis_markers = []
        for detection in detections[:20]:
            d_pair = DistrictDashboardService._detection_lat_lng_pair(detection)
            if not d_pair:
                continue
            camp = detection.camp or DistrictDashboardService._camp_name(detection.farmer)
            gis_markers.append(
                {
                    "id": str(detection.id),
                    "label": f"{camp} • {detection.disease_label}",
                    "short": camp[:20],
                    "lat": d_pair[0],
                    "lng": d_pair[1],
                    "severityClass": DistrictDashboardService._severity_class(detection.severity),
                }
            )
        if not gis_markers:
            for farmer in farmers[:20]:
                f_pair = DistrictDashboardService._farmer_lat_lng_pair(farmer)
                if not f_pair:
                    continue
                camp = DistrictDashboardService._camp_name(farmer)
                gis_markers.append(
                    {
                        "id": str(farmer.id),
                        "label": f"{DistrictDashboardService._full_name(farmer)} • {camp}",
                        "short": camp[:20],
                        "lat": f_pair[0],
                        "lng": f_pair[1],
                        "severityClass": "is-low",
                    }
                )

        status_overrides = DistrictDashboardService.get_fraud_alert_status_overrides(user)
        fraud_alerts = []
        for detection in high_risk_detections[:10]:
            alert_id = f"cg-{detection.id}"
            fraud_alerts.append(
                {
                    "id": alert_id,
                    "severity": detection.get_severity_display(),
                    "type": detection.disease_label,
                    "farmerName": DistrictDashboardService._full_name(detection.farmer),
                    "sourceId": str(detection.id),
                    "flaggedAt": timezone.localtime(detection.created_at).strftime("%d %b %Y"),
                    "status": status_overrides.get(alert_id, "Open" if not detection.is_verified else "Under Review"),
                }
            )
        for payment in failed_payments[:10]:
            alert_id = f"pay-{payment.id}"
            fraud_alerts.append(
                {
                    "id": alert_id,
                    "severity": "High",
                    "type": payment.failure_reason or "Payment failure",
                    "farmerName": DistrictDashboardService._full_name(payment.farmer),
                    "sourceId": payment.provider_reference or str(payment.id),
                    "flaggedAt": timezone.localtime(payment.updated_at).strftime("%d %b %Y"),
                    "status": status_overrides.get(alert_id, "Open"),
                }
            )

        verification_rows = [
            {
                "id": str(farmer.id),
                "photoUrl": farmer.photo_url or "",
                "name": DistrictDashboardService._full_name(farmer),
                "nrc": farmer.nrc_number,
                "camp": DistrictDashboardService._camp_name(farmer),
                "gps": DistrictDashboardService._gps_label(farmer),
                "registeredAt": timezone.localtime(farmer.created_at).strftime("%d %b %Y"),
                "registeringCeo": getattr(farmer.registered_by, "full_name", "—") if farmer.registered_by else "—",
                "verifiedStatus": "Verified" if farmer.is_verified else "Pending",
            }
            for farmer in farmers[:50]
            if not farmer.is_verified
        ]

        farmer_rows = []
        for farmer in farmers[:100]:
            score, score_band = DistrictDashboardService._farmer_score(farmer, payments)
            farmer_rows.append({
                "id": str(farmer.id),
                "photoUrl": farmer.photo_url or "",
                "fullName": DistrictDashboardService._full_name(farmer),
                "nrc": farmer.nrc_number,
                "phone": farmer.phone_number,
                "gender": farmer.get_gender_display(),
                "dateOfBirth": farmer.date_of_birth.strftime("%d %b %Y") if farmer.date_of_birth else "—",
                "joinedDate": timezone.localtime(farmer.created_at).strftime("%d %b %Y"),
                "camp": DistrictDashboardService._camp_name(farmer),
                "village": farmer.village,
                "district": farmer.district_name,
                "province": farmer.province_name,
                "primaryCrop": farmer.primary_crop,
                "farmSizeHa": float(farmer.total_land_hectares or 0),
                "farmingType": farmer.get_farming_type_display(),
                "cooperative": getattr(farmer.cooperative, "name", "") or farmer.cooperative_name,
                "verifiedStatus": "Verified" if farmer.is_verified else "Pending",
                "gpsLocation": DistrictDashboardService._farmer_gps_location_dict(farmer),
                "mobileMoney": farmer.mobile_money_number,
                "bankDetails": f"{farmer.bank_name} • {farmer.bank_account_number}".strip(" •"),
                "farmerScore": score,
                "farmerScoreBand": score_band,
            })

        audit_log = []
        for farmer in farmers[:20]:
            audit_log.append(
                {
                    "id": f"farmer-{farmer.id}",
                    "timestamp": timezone.localtime(farmer.updated_at).strftime("%d %b %Y %H:%M"),
                    "actor": getattr(farmer.registered_by, "full_name", "System"),
                    "action": "VERIFY" if farmer.is_verified else "CREATE",
                    "objectType": "Farmer",
                    "objectId": str(farmer.id),
                }
            )

        listing_rows = [
            {
                "id": str(listing.id),
                "reference": listing.reference_code,
                "farmerId": str(listing.farmer_id),
                "farmerName": DistrictDashboardService._full_name(listing.farmer),
                "camp": DistrictDashboardService._camp_name(listing.farmer),
                "produce": listing.produce_name,
                "quantity": float(listing.quantity),
                "unit": listing.unit,
                "priceZmw": float(listing.price_zmw),
                "status": listing.status,
                "createdAt": timezone.localtime(listing.created_at).strftime("%d %b %Y"),
            }
            for listing in listings[:100]
        ]

        payment_rows = []
        for payment in payments[:100]:
            block = block_by_payment_id.get(str(payment.id))
            payment_rows.append(
                {
                    "id": str(payment.id),
                    "farmerId": str(payment.farmer_id),
                    "farmerName": DistrictDashboardService._full_name(payment.farmer),
                    "amount": float(payment.amount),
                    "provider": payment.get_provider_display(),
                    "status": payment.status,
                    "initiatedBy": getattr(payment.initiated_by, "full_name", "—") if payment.initiated_by else "—",
                    "initiatedAt": timezone.localtime(payment.created_at).strftime("%d %b %Y %H:%M"),
                    "authorisedBy": payment.metadata.get("authorised_by_name") if isinstance(payment.metadata, dict) else "-",
                    "currency": payment.currency,
                    "idempotencyKey": payment.idempotency_key,
                    "blockIndex": getattr(block, "index", None),
                    "blockHash": getattr(block, "block_hash", ""),
                    "txHash": getattr(block, "polygon_tx_hash", "") or "",
                    "timeline": DistrictDashboardService._payment_timeline(payment),
                    "failureReason": payment.failure_reason,
                }
            )

        return {
            "summary": {
                "totalFarmers": total_farmers,
                "verifiedFarmers": verified_farmers,
                "unverifiedFarmers": pending_verifications,
                "pendingVerifications": pending_verifications,
                "paymentsAwaitingCount": len(pending_payments),
                "paymentsAwaitingAmount": float(pending_payment_total),
                "activeListings": active_listings,
                "listingsAwaitingReview": listings_awaiting_review,
                "openFraudAlerts": len(high_risk_detections) + len(failed_payments),
            },
            "campRegistrations": camp_registrations,
            "listingBreakdown": listing_breakdown,
            "weeklyPayments": weekly_payments,
            "forecast": {
                "banner": DistrictDashboardService._risk_banner(risk_alert_percent),
                "riskAlertPercent": risk_alert_percent,
                "crops": forecast_crops,
            },
            "gisMarkers": gis_markers,
            "fraudAlerts": fraud_alerts[:20],
            "verifications": verification_rows,
            "farmers": farmer_rows,
            "listings": listing_rows,
            "payments": payment_rows,
            "auditLog": audit_log,
            "cropDistribution": crop_distribution,
            "providerDisbursement": provider_disbursement,
        }
