"""Operations workflows: assignment, status changes, documents, cold chain, consent and alerts."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.farmers.models import Farmer
from apps.marketplace.models import ListingInquiry
from apps.notifications.models import NotificationLog
from utils.audit import log_audit_event
from utils.domain_errors import DomainError, WorkflowStateError

from .models import (
    Delivery,
    DeliveryDocument,
    DeliveryEvent,
    DeliveryNotification,
    FarmerConsent,
    TemperatureReading,
)
from .permissions import ACCESS_ADMIN, ACCESS_OFFICER, operations_access

S = Delivery.Status
DOCUMENT_MAX_BYTES = 10 * 1024 * 1024


class OperationsError(DomainError):
    code = "OPERATIONS_ERROR"


class OperationsPermissionError(OperationsError):
    code = "PERMISSION_DENIED"


# ── Scope ────────────────────────────────────────────────────────────


def farmer_district_q(prefix: str, district: str) -> Q:
    return (
        Q(**{f"{prefix}district_text__iexact": district})
        | Q(**{f"{prefix}district_ref__name__iexact": district})
        | Q(**{f"{prefix}camp__district__name__iexact": district})
    )


def deliveries_visible_to(user):
    queryset = Delivery.objects.select_related(
        "farmer", "farmer__camp__district__province", "buyer", "buyer__buyer_profile", "driver",
        "driver__driver_profile", "transporter", "inquiry__listing", "created_by", "cold_chain_provider",
    )
    access = operations_access(user)
    if access == ACCESS_ADMIN:
        return queryset
    if access == ACCESS_OFFICER:
        scope = Q(created_by=user)
        if user.district:
            scope |= Q(collection_district__iexact=user.district) | farmer_district_q("farmer__", user.district)
        return queryset.filter(scope)
    return queryset.none()


def farmers_visible_to(user):
    queryset = Farmer.objects.select_related("camp__district__province", "district_ref").filter(is_deleted=False)
    access = operations_access(user)
    if access == ACCESS_ADMIN:
        return queryset
    if access == ACCESS_OFFICER and user.district:
        return queryset.filter(farmer_district_q("", user.district))
    return queryset.none()


# ── Timeline and SMS ─────────────────────────────────────────────────


def record_event(delivery, *, kind, message, actor, occurred_at=None, on_behalf=False):
    return DeliveryEvent.objects.create(
        delivery=delivery, kind=kind, message=message[:500], actor=actor,
        actor_role=getattr(actor, "role", "") or "", occurred_at=occurred_at or timezone.now(),
        on_behalf_of_farmer=on_behalf,
    )


def _save_with_event(delivery, *, actor, message, occurred_at=None, on_behalf=False):
    """Save a delivery; the model writes the status event with these details."""
    delivery._event_actor = actor
    delivery._event_message = message
    delivery._event_on_behalf = on_behalf
    if occurred_at:
        delivery._event_occurred_at = occurred_at
    delivery.save()


def _send_sms(delivery, *, phone, recipient_role, purpose, body):
    if not phone:
        return None
    from apps.notifications.services import SMSService

    log = SMSService.send(phone, body)
    return DeliveryNotification.objects.create(
        delivery=delivery, notification=log, recipient_role=recipient_role, purpose=purpose
    )


def _recipient_phone(delivery) -> str:
    return delivery.buyer.phone_number if delivery.buyer_id else delivery.buyer_phone


STATUS_SMS = {
    S.ASSIGNED: "Ulimi Connect {ref}: {driver} ({driver_phone}) will collect your {produce}{date}.",
    S.COLLECTED: "Ulimi Connect {ref}: your {produce} has been collected by {driver}.",
    S.IN_TRANSIT: "Ulimi Connect {ref}: {produce} is on the way to {destination}.",
    S.DELIVERED: "Ulimi Connect {ref}: {produce} has been delivered to {destination}.",
    S.CANCELLED: "Ulimi Connect {ref}: the delivery of {produce} has been cancelled. Reason: {reason}",
}


def notify_status(delivery, status):
    template = STATUS_SMS.get(status)
    if not template:
        return []
    driver = delivery.driver
    body = template.format(
        ref=delivery.reference_code,
        produce=f"{delivery.quantity.normalize():f} {delivery.unit} {delivery.produce}",
        driver=driver.full_name if driver else "the driver",
        driver_phone=driver.phone_number if driver else "",
        date=f" on {delivery.preferred_date.strftime('%d %b')}" if delivery.preferred_date else "",
        destination=delivery.delivery_district or delivery.destination,
        reason=(delivery.cancellation_reason or "not given")[:80],
    )
    purpose = DeliveryNotification.Purpose.ASSIGNMENT if status == S.ASSIGNED else DeliveryNotification.Purpose.STATUS_UPDATE
    sent = [_send_sms(delivery, phone=delivery.farmer.phone_number, recipient_role="farmer", purpose=purpose, body=body)]
    if status in (S.IN_TRANSIT, S.DELIVERED, S.CANCELLED):
        sent.append(_send_sms(delivery, phone=_recipient_phone(delivery), recipient_role="buyer", purpose=purpose, body=body))
    if status == S.ASSIGNED and driver:
        # The driver gets the place and reference; the farmer's number is shared only with consent.
        driver_body = (
            f"Ulimi Connect {delivery.reference_code}: collect {delivery.produce} from "
            f"{delivery.farmer.first_name} at {delivery.pickup}. Deliver to {delivery.destination}. "
            "Details are in the Ulimi Connect app."
        )
        sent.append(_send_sms(delivery, phone=driver.phone_number, recipient_role="driver", purpose=purpose, body=driver_body))
    return [item for item in sent if item]


# ── Create / update ─────────────────────────────────────────────────


def _validate_dates(collection_date, delivery_date):
    if collection_date and delivery_date and delivery_date < collection_date:
        raise OperationsError("The delivery date cannot be before the collection date.")


def _validate_temperatures(cold_chain_required, low, high):
    if (low is None) != (high is None):
        raise OperationsError("Enter both minimum and maximum temperatures, or leave both blank.")
    if low is not None and low > high:
        raise OperationsError("The minimum temperature cannot be above the maximum.")
    if low is not None and not cold_chain_required:
        raise OperationsError("Select cold chain when entering a temperature range.")


def _link_inquiry(data: dict, farmer: Farmer):
    inquiry: ListingInquiry | None = data.get("inquiry")
    if inquiry is None:
        return
    if inquiry.offer_price is not None:
        raise OperationsError("Transport for this offer is booked when the farmer accepts it.")
    if inquiry.listing.farmer_id != farmer.id:
        raise OperationsError("The marketplace deal belongs to a different farmer.")
    if inquiry.status not in (ListingInquiry.Status.RESPONDED, ListingInquiry.Status.COMPLETED):
        raise OperationsError("Only deals the farmer has responded to or completed can be linked.")
    if data.get("buyer") and data["buyer"].id != inquiry.buyer_id:
        raise OperationsError("The buyer does not match the buyer on the marketplace deal.")
    data["buyer"] = inquiry.buyer
    if not data.get("produce"):
        data["produce"] = inquiry.listing.produce_name
    if not data.get("unit"):
        data["unit"] = inquiry.listing.get_unit_display()


@transaction.atomic
def create_delivery(*, user, data: dict, consent: dict | None = None) -> Delivery:
    access = operations_access(user)
    if access is None:
        raise OperationsPermissionError("You are not authorised to create delivery requests.")
    farmer: Farmer = data["farmer"]
    if not farmers_visible_to(user).filter(pk=farmer.pk).exists():
        raise OperationsPermissionError("You can only arrange deliveries for farmers in your district.")
    if not farmer.is_verified:
        raise OperationsError("The farmer must be verified before a delivery can be arranged.")
    buyer = data.get("buyer")
    if buyer is not None and buyer.role != "buyer":
        raise OperationsError("The selected account is not a buyer.")
    if not buyer and not data.get("inquiry") and not data.get("buyer_name"):
        raise OperationsError("Choose a buyer, link a marketplace deal, or give the recipient's name.")
    _link_inquiry(data, farmer)
    if not data.get("produce") or not data.get("unit"):
        raise OperationsError("Enter the produce and unit, or link a marketplace deal.")
    _validate_dates(data.get("preferred_date"), data.get("requested_delivery_date"))
    _validate_temperatures(data.get("cold_chain_required", False), data.get("min_temperature"), data.get("max_temperature"))

    if access == ACCESS_OFFICER:
        if not consent:
            raise OperationsError("Record the farmer's consent before creating a request on their behalf.")
        data["channel"] = Delivery.Channel.OFFICER
    elif consent:
        data["channel"] = Delivery.Channel.OFFICER
    elif data.get("channel") not in (Delivery.Channel.ADMIN_WEB, Delivery.Channel.PHONE):
        data["channel"] = Delivery.Channel.ADMIN_WEB

    if not (data.get("pickup") or "").strip():
        data["pickup"] = ", ".join(p for p in (farmer.village, farmer.camp_name, farmer.district_name) if p) or "Farmer's location"
    if not data.get("collection_district"):
        data["collection_district"] = farmer.district_name
    if not data.get("collection_province"):
        data["collection_province"] = farmer.province_name

    on_behalf = data["channel"] == Delivery.Channel.OFFICER
    delivery = Delivery(created_by=user, **data)
    _save_with_event(
        delivery, actor=user, on_behalf=on_behalf,
        message=f"Delivery requested via {delivery.get_channel_display().lower()}.",
    )
    if consent:
        record_consent(delivery=delivery, user=user, **consent)
    log_audit_event("delivery_created", delivery_id=delivery.id, user_id=user.id, channel=delivery.channel)
    return delivery


EDITABLE_STATUSES = (S.REQUESTED, S.ASSIGNED)


@transaction.atomic
def update_delivery(delivery: Delivery, *, user, data: dict) -> Delivery:
    if delivery.status not in EDITABLE_STATUSES:
        raise WorkflowStateError("Details can only be changed before the produce is collected.")
    if operations_access(user) != ACCESS_ADMIN and delivery.created_by_id != user.id:
        raise OperationsPermissionError("Only administrators or the officer who created this request can edit it.")
    if delivery.inquiry_id and delivery.inquiry.offer_price is not None and any(
        value != getattr(delivery, key) for key, value in data.items()
        if key in {"transport_cost_zmw", "cost_payer", "preferred_date", "quantity", "unit", "produce", "destination", "pickup"}
    ):
        raise OperationsError("The agreed offer fixes the load, route, date and fee.")
    merged = {f: data.get(f, getattr(delivery, f)) for f in ("preferred_date", "requested_delivery_date", "cold_chain_required", "min_temperature", "max_temperature")}
    _validate_dates(merged["preferred_date"], merged["requested_delivery_date"])
    _validate_temperatures(merged["cold_chain_required"], merged["min_temperature"], merged["max_temperature"])
    changed = [field for field, value in data.items() if getattr(delivery, field) != value]
    for field in changed:
        setattr(delivery, field, data[field])
    if changed:
        delivery.save()
        record_event(
            delivery, kind=DeliveryEvent.Kind.NOTE, actor=user,
            message="Details updated: " + ", ".join(f.replace("_", " ") for f in changed) + ".",
        )
    return delivery


# ── Assignment and status ───────────────────────────────────────────

TRANSITIONS: dict[str, set[str]] = {
    S.REQUESTED: {S.ASSIGNED, S.CANCELLED},
    S.ASSIGNED: {S.REQUESTED, S.COLLECTED, S.CANCELLED},
    S.COLLECTED: {S.IN_TRANSIT, S.DELIVERED, S.CANCELLED},
    S.IN_TRANSIT: {S.DELIVERED, S.CANCELLED},
    S.DELIVERED: set(),
    S.CANCELLED: set(),
}
OFFICER_TRANSITIONS = {S.COLLECTED, S.IN_TRANSIT, S.DELIVERED, S.CANCELLED}
STATUS_ORDER = [S.REQUESTED, S.ASSIGNED, S.COLLECTED, S.IN_TRANSIT, S.DELIVERED, S.CANCELLED]


def allowed_transitions(delivery: Delivery, user) -> list[str]:
    """Status changes this user may record here. ASSIGNED is reached through assign_driver()."""
    access = operations_access(user)
    options = set(TRANSITIONS.get(delivery.status, set()))
    if access == ACCESS_OFFICER:
        options &= OFFICER_TRANSITIONS
        if delivery.created_by_id != user.id:
            options.discard(S.CANCELLED)
    elif access != ACCESS_ADMIN:
        return []
    if delivery.status == S.ASSIGNED and not delivery.driver_id:
        options.discard(S.COLLECTED)
    return [s.value for s in STATUS_ORDER if s in options and s != S.ASSIGNED]


def driver_is_available(driver) -> tuple[bool, str]:
    if driver.role != "driver":
        return False, "The selected account is not a driver."
    if not driver.is_active:
        return False, "This driver's account is deactivated."
    profile = getattr(driver, "driver_profile", None)
    if profile is not None and not profile.is_available:
        return False, "This driver is marked unavailable."
    return True, ""


@transaction.atomic
def assign_driver(delivery: Delivery, *, user, driver, transporter=None, note="", notify=True):
    if operations_access(user) != ACCESS_ADMIN:
        raise OperationsPermissionError("Only system administrators can assign drivers.")
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if delivery.status not in Delivery.ACTIVE_STATUSES:
        raise WorkflowStateError(f"A driver cannot be assigned to a {delivery.get_status_display().lower()} delivery.")
    ok, reason = driver_is_available(driver)
    if not ok:
        raise OperationsError(reason)
    profile = getattr(driver, "driver_profile", None)
    if delivery.cold_chain_required and not (profile and profile.has_refrigeration):
        if delivery.cold_chain_provider_role not in (Delivery.ColdChainProviderRole.TRANSPORT, Delivery.ColdChainProviderRole.BOTH) or not delivery.cold_chain_provider_id:
            raise OperationsError(
                "This delivery needs cold chain. Choose a driver with a refrigerated vehicle, "
                "or record the refrigerated transport provider first."
            )
    previous = delivery.driver
    delivery.driver = driver
    delivery.transporter = transporter or (profile.transporter if profile else None)
    if previous and previous.pk != driver.pk:
        message = f"Driver changed from {previous.full_name} to {driver.full_name}."
    else:
        message = f"{driver.full_name} assigned" + (f" ({delivery.transporter.name})" if delivery.transporter else "") + "."
    if note:
        message += f" Note: {note.strip()}"
    if delivery.status == S.REQUESTED:
        delivery.status = S.ASSIGNED
        _save_with_event(delivery, actor=user, message=message)
    else:
        delivery.save()
        record_event(delivery, kind=DeliveryEvent.Kind.ASSIGNMENT, actor=user, message=message)
    if notify:
        notify_status(delivery, S.ASSIGNED)
    log_audit_event("delivery_driver_assigned", delivery_id=delivery.id, driver_id=driver.id, user_id=user.id)
    return delivery


@transaction.atomic
def transition(delivery: Delivery, *, user, to_status: str, note="", occurred_at=None, reason="", notify=True):
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if to_status == S.ASSIGNED:
        raise OperationsError("Assign a driver to move a request to assigned.")
    if to_status not in TRANSITIONS.get(delivery.status, set()):
        raise WorkflowStateError(
            f"A delivery cannot go from {delivery.get_status_display().lower()} to {S(to_status).label.lower()}."
        )
    if to_status not in allowed_transitions(delivery, user):
        raise OperationsPermissionError("You are not allowed to make this change.")
    now = timezone.now()
    occurred_at = occurred_at or now
    if occurred_at > now + timedelta(minutes=5):
        raise OperationsError("The time this happened cannot be in the future.")
    if occurred_at < delivery.created_at - timedelta(days=1):
        raise OperationsError("The time this happened cannot be before the request was made.")
    reason = (reason or "").strip()
    if to_status == S.CANCELLED and not reason:
        raise OperationsError("Give a reason for cancelling.")

    delivery.status = to_status
    if to_status == S.REQUESTED:
        delivery.driver = None
        delivery.transporter = None
        delivery.assigned_at = None
    if to_status == S.CANCELLED:
        delivery.cancellation_reason = reason
    message = "Driver unassigned; back to requested." if to_status == S.REQUESTED else f"{S(to_status).label}."
    if reason:
        message += f" Reason: {reason}"
    if note:
        message += f" Note: {note.strip()}"
    on_behalf = operations_access(user) == ACCESS_OFFICER and to_status == S.COLLECTED
    _save_with_event(delivery, actor=user, message=message, occurred_at=occurred_at, on_behalf=on_behalf)
    if notify:
        notify_status(delivery, to_status)
    log_audit_event("delivery_status_changed", delivery_id=delivery.id, user_id=user.id, to_status=to_status)
    return delivery


# ── Documents ───────────────────────────────────────────────────────

DOCUMENT_SIGNATURES = {"application/pdf": b"%PDF-", "image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}


def sniff_document_type(head: bytes) -> str | None:
    for content_type, magic in DOCUMENT_SIGNATURES.items():
        if head.startswith(magic):
            return content_type
    return None


@transaction.atomic
def upload_document(delivery, *, user, uploaded_file, kind, reference, issued_by="", notes=""):
    if delivery.status == S.CANCELLED:
        raise WorkflowStateError("Documents cannot be added to a cancelled delivery.")
    if kind == DeliveryDocument.Kind.POD and delivery.status not in (S.COLLECTED, S.IN_TRANSIT, S.DELIVERED):
        raise WorkflowStateError("A proof of delivery can only be added once the produce has been collected.")
    if uploaded_file.size == 0:
        raise OperationsError("The file is empty.")
    if uploaded_file.size > DOCUMENT_MAX_BYTES:
        raise OperationsError("The file must be 10 MB or smaller.")
    head = uploaded_file.read(8)
    uploaded_file.seek(0)
    content_type = sniff_document_type(head)
    if content_type is None:
        raise OperationsError("Upload a PDF, JPEG or PNG file.")
    reference = reference.strip()
    if delivery.documents.filter(kind=kind, reference__iexact=reference).exists():
        raise OperationsError("A document of this type with this reference is already on this delivery.")
    digest = hashlib.sha256()
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
    uploaded_file.seek(0)
    document = DeliveryDocument.objects.create(
        delivery=delivery, kind=kind, reference=reference, file=uploaded_file, uploaded_by=user,
        issued_by=issued_by.strip(), original_filename=(uploaded_file.name or "document")[:200],
        content_type=content_type, size_bytes=uploaded_file.size, sha256=digest.hexdigest(), notes=notes.strip(),
    )
    label = "PRCN copy" if kind == DeliveryDocument.Kind.PRCN else "Proof of delivery"
    record_event(delivery, kind=DeliveryEvent.Kind.DOCUMENT, actor=user, message=f"{label} uploaded, reference {reference}.")
    log_audit_event(
        "delivery_document_uploaded", delivery_id=delivery.id, document_id=document.id,
        kind=kind, user_id=user.id, sha256=document.sha256,
    )
    return document


# ── Cold chain ──────────────────────────────────────────────────────


@transaction.atomic
def set_cold_chain(delivery, *, user, data: dict) -> Delivery:
    if delivery.status in (S.DELIVERED, S.CANCELLED):
        raise WorkflowStateError("Cold-chain details cannot be changed after the delivery has closed.")
    _validate_temperatures(True, data["min_temperature"], data["max_temperature"])
    for field, value in data.items():
        setattr(delivery, field, value)
    delivery.cold_chain_required = True
    delivery.save()
    record_event(
        delivery, kind=DeliveryEvent.Kind.NOTE, actor=user,
        message=f"Cold-chain range set to {delivery.min_temperature} to {delivery.max_temperature} °C.",
    )
    return delivery


@transaction.atomic
def add_reading(delivery, *, user, temperature_c, read_at, source, location_note=""):
    if not delivery.has_temperature_range:
        raise OperationsError("Set the required temperature range before recording readings.")
    if delivery.status == S.CANCELLED:
        raise WorkflowStateError("Readings cannot be added to a cancelled delivery.")
    if read_at > timezone.now() + timedelta(minutes=5):
        raise OperationsError("The reading time cannot be in the future.")
    reading = TemperatureReading.objects.create(
        delivery=delivery, temperature_c=temperature_c, read_at=read_at, source=source,
        location_note=location_note, recorded_by=user,
    )
    out_of_range = not (delivery.min_temperature <= temperature_c <= delivery.max_temperature)
    record_event(
        delivery, kind=DeliveryEvent.Kind.READING, actor=user, occurred_at=read_at,
        message=f"Recorded {temperature_c} °C ({reading.get_source_display().lower()})"
        + (", outside the required range." if out_of_range else "."),
    )
    return reading


# ── Consent ─────────────────────────────────────────────────────────


@transaction.atomic
def record_consent(*, delivery, user, method, scopes, statement_read, consent_given_at, language="en", send_sms=True):
    if operations_access(user) is None:
        raise OperationsPermissionError("Only authorised officers and administrators can record farmer consent.")
    if not scopes:
        raise OperationsError("Say what the farmer agreed to.")
    if consent_given_at > timezone.now() + timedelta(minutes=5):
        raise OperationsError("The consent time cannot be in the future.")
    consent = FarmerConsent.objects.create(
        delivery=delivery, farmer=delivery.farmer, officer=user, method=method, scopes=list(scopes),
        statement_read=statement_read, consent_given_at=consent_given_at, language=language,
    )
    labels = [FarmerConsent.Scope(s).label.lower() for s in scopes]
    record_event(
        delivery, kind=DeliveryEvent.Kind.CONSENT, actor=user, occurred_at=consent_given_at, on_behalf=True,
        message=f"Farmer consent recorded ({consent.get_method_display().lower()}): " + "; ".join(labels) + ".",
    )
    if send_sms:
        body = (
            f"Ulimi Connect {delivery.reference_code}: {user.full_name} recorded that you agreed to: "
            f"{'; '.join(labels)}. If this is wrong, call your extension office."
        )
        link = _send_sms(
            delivery, phone=delivery.farmer.phone_number, recipient_role="farmer",
            purpose=DeliveryNotification.Purpose.CONSENT_CONFIRMATION, body=body[:300],
        )
        if link:
            consent.sms_confirmation = link.notification
            consent.save(update_fields=["sms_confirmation"])
    log_audit_event("delivery_consent_recorded", delivery_id=delivery.id, consent_id=consent.id, officer_id=user.id)
    return consent


# ── Attention flags ─────────────────────────────────────────────────


def _alert(code, severity, message):
    return {"code": code, "severity": severity, "message": message}


def cold_chain_alerts(delivery, now=None) -> list[dict]:
    now = now or timezone.now()
    if not delivery.cold_chain_required or delivery.status == S.CANCELLED:
        return []
    if not delivery.has_temperature_range:
        return [_alert("cold_chain_not_configured", "warning", "Cold chain is required but no temperature range is set.")]
    low, high = delivery.min_temperature, delivery.max_temperature
    alerts = []
    readings = list(delivery.temperature_readings.all())
    out = [r for r in readings if not (low <= r.temperature_c <= high)]
    if out:
        worst = max(out, key=lambda r: max(low - r.temperature_c, r.temperature_c - high))
        alerts.append(_alert(
            "temperature_out_of_range", "critical",
            f"{len(out)} recorded reading(s) outside {low:g} to {high:g} °C (furthest: {worst.temperature_c} °C).",
        ))
    if delivery.status in Delivery.MOVING_STATUSES:
        started = delivery.collected_at or delivery.updated_at
        since = [r.read_at for r in readings if r.read_at >= started]
        last = max(since) if since else started
        if now - last > timedelta(minutes=delivery.reading_interval_minutes):
            minutes = int((now - last).total_seconds() // 60)
            alerts.append(_alert(
                "temperature_reading_missing", "warning",
                ("No reading recorded since collection" if not since else "No reading recorded")
                + f" for {minutes} minutes (expected every {delivery.reading_interval_minutes}).",
            ))
    return alerts


def delivery_alerts(delivery, now=None) -> list[dict]:
    now = now or timezone.now()
    today = timezone.localdate(now)
    alerts = []
    if delivery.status == S.REQUESTED and (delivery.preferred_date is None or delivery.preferred_date <= today + timedelta(days=1)):
        alerts.append(_alert(
            "unassigned_due", "warning",
            "No driver assigned and no collection date set." if delivery.preferred_date is None
            else "Collection is due within a day and no driver is assigned.",
        ))
    if delivery.status == S.ASSIGNED and delivery.preferred_date and delivery.preferred_date < today:
        alerts.append(_alert("collection_overdue", "warning", "The collection date has passed and it is not recorded as collected."))
    if delivery.status in Delivery.MOVING_STATUSES and delivery.requested_delivery_date and delivery.requested_delivery_date < today:
        alerts.append(_alert("delivery_overdue", "warning", "The delivery date has passed."))
    if delivery.status == S.DELIVERED and not any(d.kind == DeliveryDocument.Kind.POD for d in delivery.documents.all()):
        alerts.append(_alert("missing_pod", "info", "Delivered, but no proof of delivery has been uploaded."))
    if delivery.status in (S.ASSIGNED, *Delivery.MOVING_STATUSES) and delivery.cost_payer == Delivery.CostPayer.NOT_AGREED:
        alerts.append(_alert("cost_payer_not_agreed", "info", "Who pays for transport has not been agreed."))
    if any(n.notification.status == NotificationLog.Status.FAILED for n in delivery.notifications.all()):
        alerts.append(_alert("sms_failed", "warning", "An SMS about this delivery failed to send."))
    alerts.extend(cold_chain_alerts(delivery, now))
    return alerts


def with_alert_prefetch(queryset):
    return queryset.prefetch_related("documents", "temperature_readings", "notifications__notification")


SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}


def dashboard(user) -> dict:
    deliveries = deliveries_visible_to(user)
    counts = dict.fromkeys(S.values, 0)
    for row in deliveries.order_by().values("status").annotate(n=Count("id")):
        counts[row["status"]] = row["n"]
    recent = timezone.now() - timedelta(days=30)
    candidates = with_alert_prefetch(
        deliveries.filter(Q(status__in=Delivery.ACTIVE_STATUSES) | Q(status=S.DELIVERED, delivered_at__gte=recent))
    )[:500]
    attention = []
    for delivery in candidates:
        alerts = delivery_alerts(delivery)
        if alerts:
            attention.append({
                "id": str(delivery.id), "reference_code": delivery.reference_code, "status": delivery.status,
                "produce": delivery.produce, "farmer_name": delivery.farmer.full_name,
                "collection_district": delivery.collection_district, "preferred_date": delivery.preferred_date,
                "alerts": alerts,
            })
    attention.sort(key=lambda item: min(SEVERITY_RANK[a["severity"]] for a in item["alerts"]))
    today = timezone.localdate()
    return {
        "counts": {
            "requested": counts[S.REQUESTED],
            "assigned": counts[S.ASSIGNED],
            "collected": counts[S.COLLECTED],
            "in_transit": counts[S.IN_TRANSIT],
            "in_progress": counts[S.ASSIGNED] + counts[S.COLLECTED] + counts[S.IN_TRANSIT],
            "completed": counts[S.DELIVERED],
            "cancelled": counts[S.CANCELLED],
            "total": sum(counts.values()),
            "needs_attention": len(attention),
        },
        "collections_today": deliveries.filter(preferred_date=today, status__in=(S.REQUESTED, S.ASSIGNED)).count(),
        "attention": attention[:50],
        "generated_at": timezone.now(),
    }
