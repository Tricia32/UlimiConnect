"""Marketplace business logic. Views and the USSD menu delegate here."""
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation
from importlib import import_module

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.farmers.models import CropType, Farmer

from .models import (
    BuyerProfile,
    ListingInquiry,
    ListingReport,
    ProduceListing,
    Rating,
    default_listing_expiry,
)

logger = logging.getLogger("apps.marketplace")
log_audit_event = import_module("utils.audit").log_audit_event


class MarketplaceError(Exception):
    """A marketplace rule was broken; the message is safe to show to the user."""


class MarketplacePermissionError(MarketplaceError):
    """The acting user is not allowed to do this."""


def _send_sms(phone_number: str, message: str) -> bool:
    """Best-effort SMS. A failed SMS never blocks a marketplace action."""
    if not phone_number:
        return False
    try:
        sms_service = import_module("apps.notifications.services").SMSService
        result = sms_service.send(phone_number, message)
        return result.status in {"SENT", "DELIVERED"}
    except Exception:  # noqa: BLE001
        logger.exception("Marketplace SMS failed for %s", phone_number)
        return False


def _to_decimal(value, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise MarketplaceError(f"{field} must be a number.") from exc
    if number <= 0:
        raise MarketplaceError(f"{field} must be greater than zero.")
    return number.quantize(Decimal("0.01"))


class ListingService:
    MAX_OPEN_LISTINGS_PER_FARMER = 20

    @staticmethod
    def _resolve_crop_type(produce_name: str, crop_type=None):
        if crop_type is not None:
            return crop_type
        return CropType.objects.filter(name__iexact=produce_name.strip(), is_active=True).first()

    @classmethod
    @transaction.atomic
    def create_listing(
        cls,
        *,
        farmer: Farmer,
        produce_name: str,
        quantity,
        unit: str,
        price_zmw,
        contact_consent: bool,
        created_by=None,
        source: str = ProduceListing.Source.APP,
        description: str = "",
        location_note: str = "",
        crop_type=None,
        available_from=None, meeting_lat=None, meeting_lng=None,
    ) -> ProduceListing:
        if farmer.is_deleted:
            raise MarketplaceError("This farmer profile is no longer active.")
        if not farmer.is_verified:
            raise MarketplaceError(
                "Your farmer profile must be verified by an extension officer before you can sell."
            )
        if not contact_consent:
            raise MarketplaceError(
                "You must agree to share your phone number with buyers who enquire."
            )
        name = " ".join(str(produce_name or "").split())
        if not name:
            raise MarketplaceError("Produce name is required.")
        if unit not in ProduceListing.Unit.values:
            raise MarketplaceError("Unknown unit.")
        if ProduceListing.open_listings().filter(farmer=farmer).count() >= cls.MAX_OPEN_LISTINGS_PER_FARMER:
            raise MarketplaceError("You have reached the limit of open listings. Close one first.")

        district = getattr(getattr(farmer, "camp", None), "district", None) or farmer.district_ref
        listing = ProduceListing.objects.create(
            farmer=farmer,
            crop_type=cls._resolve_crop_type(name, crop_type),
            produce_name=name[:100].title(),
            description=(description or "").strip(),
            quantity=_to_decimal(quantity, "Quantity"),
            unit=unit,
            price_zmw=_to_decimal(price_zmw, "Price"),
            province=farmer.province_name or "",
            district_text=farmer.district_name or "",
            district=district,
            location_note=(location_note or farmer.village or "").strip()[:160],
            available_from=available_from or timezone.localdate(), meeting_lat=meeting_lat, meeting_lng=meeting_lng,
            expires_at=default_listing_expiry(),
            source=source,
            contact_consent_at=timezone.now(),
            created_by=created_by,
        )
        log_audit_event(
            "marketplace_listing_created",
            listing_id=listing.id,
            farmer_id=farmer.id,
            source=source,
            actor_id=getattr(created_by, "id", None),
        )
        return listing

    @staticmethod
    def search(
        *,
        query: str = "",
        province: str = "",
        district: str = "",
        unit: str = "",
        crop_type_id=None,
        min_price=None,
        max_price=None,
    ):
        """Open listings matching the buyer's search. Never returns closed or removed listings."""
        queryset = ProduceListing.open_listings().select_related(
            "farmer", "farmer__user", "crop_type", "district"
        )
        query = (query or "").strip()
        if query:
            queryset = queryset.filter(
                Q(produce_name__icontains=query)
                | Q(description__icontains=query)
                | Q(crop_type__name__icontains=query)
                | Q(reference_code__iexact=query)
            )
        if province:
            queryset = queryset.filter(province__iexact=province.strip())
        if district:
            queryset = queryset.filter(
                Q(district_text__iexact=district.strip()) | Q(district__name__iexact=district.strip())
            )
        if unit:
            queryset = queryset.filter(unit=unit)
        if crop_type_id:
            queryset = queryset.filter(crop_type_id=crop_type_id)
        if min_price not in (None, ""):
            queryset = queryset.filter(price_zmw__gte=_to_decimal(min_price, "min_price"))
        if max_price not in (None, ""):
            queryset = queryset.filter(price_zmw__lte=_to_decimal(max_price, "max_price"))
        return queryset

    @staticmethod
    def _assert_owner(listing: ProduceListing, user) -> None:
        """`user` is an account, or the Farmer record itself when acting over USSD."""
        if isinstance(user, Farmer):
            if user.pk == listing.farmer_id:
                return
            raise MarketplacePermissionError("You can only change your own listings.")
        role = getattr(user, "role", None)
        if role in {"moderator", "system_admin"}:
            return
        if listing.farmer.user_id and listing.farmer.user_id == getattr(user, "id", None):
            return
        if role == "camp_extension_officer" and listing.created_by_id == getattr(user, "id", None):
            return
        raise MarketplacePermissionError("You can only change your own listings.")

    @classmethod
    @transaction.atomic
    def update_listing(cls, listing: ProduceListing, user, **changes) -> ProduceListing:
        listing.refresh_from_db(from_queryset=ProduceListing.objects.select_for_update())
        cls._assert_owner(listing, user)
        if listing.status != ProduceListing.Status.ACTIVE:
            raise MarketplaceError("Only active listings can be edited.")
        if listing.inquiries.filter(offer_price__isnull=False, status="OPEN").exists():
            raise MarketplaceError("Decline open offers before editing this listing.")
        fields = []
        if "quantity" in changes:
            listing.quantity = _to_decimal(changes["quantity"], "Quantity")
            fields.append("quantity")
        if "price_zmw" in changes:
            listing.price_zmw = _to_decimal(changes["price_zmw"], "Price")
            fields.append("price_zmw")
        if "unit" in changes:
            if changes["unit"] not in ProduceListing.Unit.values:
                raise MarketplaceError("Unknown unit.")
            listing.unit = changes["unit"]
            fields.append("unit")
        for name in ("description", "location_note", "available_from", "meeting_lat", "meeting_lng"):
            if name in changes:
                setattr(listing, name, changes[name])
                fields.append(name)
        if fields:
            listing.save(update_fields=[*fields, "updated_at"])
        return listing

    @classmethod
    @transaction.atomic
    def mark_sold(cls, listing: ProduceListing, user) -> ProduceListing:
        listing.refresh_from_db(from_queryset=ProduceListing.objects.select_for_update())
        cls._assert_owner(listing, user)
        if listing.status != ProduceListing.Status.ACTIVE:
            raise MarketplaceError("Only active listings can be marked as sold.")
        listing.status = ProduceListing.Status.SOLD
        listing.sold_at = timezone.now()
        listing.save(update_fields=["status", "sold_at", "updated_at"])
        log_audit_event("marketplace_listing_sold", listing_id=listing.id, actor_id=getattr(user, "id", None))
        return listing

    @classmethod
    @transaction.atomic
    def withdraw(cls, listing: ProduceListing, user) -> ProduceListing:
        listing.refresh_from_db(from_queryset=ProduceListing.objects.select_for_update())
        cls._assert_owner(listing, user)
        if listing.status != ProduceListing.Status.ACTIVE:
            raise MarketplaceError("Only active listings can be withdrawn.")
        listing.status = ProduceListing.Status.WITHDRAWN
        listing.save(update_fields=["status", "updated_at"])
        log_audit_event("marketplace_listing_withdrawn", listing_id=listing.id, actor_id=getattr(user, "id", None))
        return listing

    @staticmethod
    @transaction.atomic
    def remove(listing: ProduceListing, moderator, reason: str) -> ProduceListing:
        """Moderator takes a listing down. The farmer is told why by SMS."""
        reason = (reason or "").strip()
        if not reason:
            raise MarketplaceError("A reason is required to remove a listing.")
        listing.refresh_from_db(from_queryset=ProduceListing.objects.select_for_update())
        if listing.status == ProduceListing.Status.REMOVED:
            raise MarketplaceError("This listing has already been removed.")
        if listing.status == "RESERVED":
            raise MarketplaceError("Resolve the agreed collection before removing this listing.")
        listing.status = ProduceListing.Status.REMOVED
        listing.removed_at = timezone.now()
        listing.removed_by = moderator
        listing.removal_reason = reason
        listing.save(
            update_fields=["status", "removed_at", "removed_by", "removal_reason", "updated_at"]
        )
        listing.reports.filter(status=ListingReport.Status.OPEN).update(
            status=ListingReport.Status.UPHELD,
            resolved_by=moderator,
            resolved_at=timezone.now(),
        )
        log_audit_event(
            "marketplace_listing_removed",
            listing_id=listing.id,
            moderator_id=getattr(moderator, "id", None),
            reason=reason,
        )
        _send_sms(
            listing.farmer.phone_number,
            f"Ulimi Connect: your listing {listing.reference_code} ({listing.produce_name}) "
            f"was removed. Reason: {reason}",
        )
        return listing

    @staticmethod
    @transaction.atomic
    def restore(listing: ProduceListing, moderator) -> ProduceListing:
        listing.refresh_from_db(from_queryset=ProduceListing.objects.select_for_update())
        if listing.status != ProduceListing.Status.REMOVED:
            raise MarketplaceError("Only removed listings can be restored.")
        listing.status = ProduceListing.Status.ACTIVE
        listing.removed_at = None
        listing.removed_by = None
        listing.removal_reason = ""
        if listing.expires_at <= timezone.now():
            listing.expires_at = default_listing_expiry()
        listing.save(
            update_fields=[
                "status", "removed_at", "removed_by", "removal_reason", "expires_at", "updated_at",
            ]
        )
        log_audit_event(
            "marketplace_listing_restored",
            listing_id=listing.id,
            moderator_id=getattr(moderator, "id", None),
        )
        return listing

    @staticmethod
    def expire_stale() -> int:
        """Close active listings whose expiry has passed. Returns how many were closed."""
        return ProduceListing.objects.filter(
            status=ProduceListing.Status.ACTIVE, expires_at__lte=timezone.now()
        ).update(status=ProduceListing.Status.EXPIRED, updated_at=timezone.now())

    @staticmethod
    @transaction.atomic
    def report(listing: ProduceListing, reporter, reason: str, details: str = "") -> ListingReport:
        if reason not in ListingReport.Reason.values:
            raise MarketplaceError("Unknown report reason.")
        if listing.farmer.user_id and listing.farmer.user_id == reporter.id:
            raise MarketplaceError("You cannot report your own listing.")
        report, created = ListingReport.objects.get_or_create(
            listing=listing,
            reporter=reporter,
            defaults={"reason": reason, "details": (details or "").strip()[:300]},
        )
        if created:
            log_audit_event(
                "marketplace_listing_reported",
                listing_id=listing.id,
                reporter_id=reporter.id,
                reason=reason,
            )
        return report

    @staticmethod
    @transaction.atomic
    def dismiss_report(report: ListingReport, moderator) -> ListingReport:
        if report.status != ListingReport.Status.OPEN:
            raise MarketplaceError("This report has already been resolved.")
        report.status = ListingReport.Status.DISMISSED
        report.resolved_by = moderator
        report.resolved_at = timezone.now()
        report.save(update_fields=["status", "resolved_by", "resolved_at"])
        return report


class InquiryService:
    @staticmethod
    @transaction.atomic
    def create(*, listing: ProduceListing, buyer, message: str = "", quantity_wanted=None, offer_price=None, pickup_date=None, destination="") -> ListingInquiry:
        """Buyer contacts the farmer. The farmer gets the buyer's number by SMS, so it works on any phone."""
        if getattr(buyer, "role", None) != "buyer":
            raise MarketplacePermissionError("Only buyers can contact farmers about a listing.")
        if not BuyerProfile.objects.filter(user=buyer).exists():
            raise MarketplaceError("Complete your buyer profile before contacting farmers.")
        listing.refresh_from_db(from_queryset=ProduceListing.objects.select_for_update())
        if not listing.is_open:
            raise MarketplaceError("This listing is no longer available.")

        existing = ListingInquiry.objects.filter(
            listing=listing, buyer=buyer, status__in=ListingInquiry.ACTIVE_STATUSES
        ).first()
        if existing:
            if offer_price is None:
                return existing
            if existing.offer_price is not None or existing.status != "OPEN":
                raise MarketplaceError("Cancel your current enquiry or offer before replacing it.")
            # Convert an unanswered call request into a priced offer without
            # losing its history or allowing two live bids from one buyer.
            existing.status = "CANCELLED"
            existing.save(update_fields=["status", "updated_at"])
        if offer_price is not None:
            if not pickup_date or pickup_date < max(listing.available_from, timezone.localdate()):
                raise MarketplaceError("Choose a pickup date on or after the produce is ready.")
            if quantity_wanted is not None and quantity_wanted != listing.quantity:
                raise MarketplaceError("Make an offer for the entire listed quantity.")
            quantity_wanted = listing.quantity
        elif pickup_date or destination:
            raise MarketplaceError("Enter an offer price.")

        quantity = _to_decimal(quantity_wanted, "Quantity") if quantity_wanted not in (None, "") else None
        try:
            with transaction.atomic():
                inquiry = ListingInquiry.objects.create(
                    listing=listing,
                    buyer=buyer,
                    message=(message or "").strip()[:300],
                    quantity_wanted=quantity, offer_price=offer_price,
                    pickup_date=pickup_date, destination=destination,
                )
        except IntegrityError:
            return ListingInquiry.objects.get(
                listing=listing, buyer=buyer, status__in=ListingInquiry.ACTIVE_STATUSES
            )

        buyer_name = getattr(getattr(buyer, "buyer_profile", None), "display_name", "") or buyer.full_name
        wanted = f" Wants {quantity} {listing.get_unit_display()}." if quantity else ""
        if offer_price:
            wanted += f" Offers K{offer_price} per {listing.get_unit_display()} on {pickup_date}."
        sent = _send_sms(
            listing.farmer.phone_number,
            f"Ulimi Connect: {buyer_name} ({buyer.phone_number}) is interested in your "
            f"{listing.produce_name}, ref {listing.reference_code}.{wanted} Call or SMS them to agree a price.",
        )
        if sent:
            inquiry.farmer_notified_at = timezone.now()
            inquiry.save(update_fields=["farmer_notified_at", "updated_at"])
        log_audit_event(
            "marketplace_inquiry_created",
            inquiry_id=inquiry.id,
            listing_id=listing.id,
            buyer_id=buyer.id,
        )
        return inquiry

    @staticmethod
    def _is_farmer_side(inquiry: ListingInquiry, user) -> bool:
        farmer_user_id = inquiry.listing.farmer.user_id
        return bool(farmer_user_id and farmer_user_id == getattr(user, "id", None))

    @classmethod
    def visible_to(cls, user):
        queryset = ListingInquiry.objects.select_related(
            "listing", "listing__farmer", "listing__farmer__user", "buyer", "buyer__buyer_profile"
        )
        role = getattr(user, "role", None)
        if role in {"moderator", "system_admin"}:
            return queryset
        return queryset.filter(Q(buyer=user) | Q(listing__farmer__user=user))

    @classmethod
    @transaction.atomic
    def respond(cls, inquiry: ListingInquiry, user) -> ListingInquiry:
        listing = ProduceListing.objects.select_for_update().get(pk=inquiry.listing_id)
        inquiry.refresh_from_db(from_queryset=ListingInquiry.objects.select_for_update())
        if inquiry.offer_price is not None:
            raise MarketplaceError("Use the accept action for an offer.")
        if not cls._is_farmer_side(inquiry, user):
            raise MarketplacePermissionError("Only the farmer can respond to this inquiry.")
        if inquiry.status != ListingInquiry.Status.OPEN:
            raise MarketplaceError("Only open inquiries can be marked as responded.")
        inquiry.status = ListingInquiry.Status.RESPONDED
        inquiry.responded_at = timezone.now()
        inquiry.save(update_fields=["status", "responded_at", "updated_at"])
        return inquiry

    @staticmethod
    def _release_collection(listing, inquiry):
        if inquiry.accepted_at:
            if (inquiry.received_at or (inquiry.destination and not inquiry.deliveries.filter(status="CANCELLED").exists())):
                raise MarketplaceError("Cancel the delivery with operations before releasing this agreement.")
            if listing.status == "RESERVED":
                listing.status = "ACTIVE"
                listing.expires_at = default_listing_expiry()
                listing.save(update_fields=["status", "expires_at", "updated_at"])

    @classmethod
    @transaction.atomic
    def decline(cls, inquiry: ListingInquiry, user) -> ListingInquiry:
        listing = ProduceListing.objects.select_for_update().get(pk=inquiry.listing_id)
        inquiry.refresh_from_db(from_queryset=ListingInquiry.objects.select_for_update())
        if not cls._is_farmer_side(inquiry, user):
            raise MarketplacePermissionError("Only the farmer can decline this inquiry.")
        if inquiry.status not in ListingInquiry.ACTIVE_STATUSES:
            raise MarketplaceError("This inquiry is already closed.")
        cls._release_collection(listing, inquiry)
        inquiry.status = ListingInquiry.Status.DECLINED
        inquiry.save(update_fields=["status", "updated_at"])
        return inquiry

    @classmethod
    @transaction.atomic
    def cancel(cls, inquiry: ListingInquiry, user) -> ListingInquiry:
        listing = ProduceListing.objects.select_for_update().get(pk=inquiry.listing_id)
        inquiry.refresh_from_db(from_queryset=ListingInquiry.objects.select_for_update())
        if inquiry.buyer_id != getattr(user, "id", None):
            raise MarketplacePermissionError("Only the buyer can cancel this inquiry.")
        if inquiry.status not in ListingInquiry.ACTIVE_STATUSES:
            raise MarketplaceError("This inquiry is already closed.")
        cls._release_collection(listing, inquiry)
        inquiry.status = ListingInquiry.Status.CANCELLED
        inquiry.save(update_fields=["status", "updated_at"])
        return inquiry

    @classmethod
    @transaction.atomic
    def complete(cls, inquiry: ListingInquiry, user, *, mark_listing_sold: bool = False) -> ListingInquiry:
        """The farmer confirms that a deal with this buyer happened. This unlocks ratings."""
        listing = ProduceListing.objects.select_for_update().get(pk=inquiry.listing_id)
        inquiry.refresh_from_db(from_queryset=ListingInquiry.objects.select_for_update())
        if inquiry.offer_price is not None:
            if not inquiry.received_at or listing.status != "RESERVED":
                raise MarketplaceError("Wait for buyer confirmation of receipt.")
            listing.status = "SOLD"
            listing.sold_at = timezone.now()
            listing.save(update_fields=["status", "sold_at", "updated_at"])
        elif listing.status == "RESERVED":
            raise MarketplaceError("A collection is already agreed.")
        if not cls._is_farmer_side(inquiry, user):
            raise MarketplacePermissionError("Only the farmer can confirm a completed deal.")
        if inquiry.status not in ListingInquiry.ACTIVE_STATUSES:
            raise MarketplaceError("This inquiry is already closed.")
        inquiry.status = ListingInquiry.Status.COMPLETED
        inquiry.completed_at = timezone.now()
        inquiry.save(update_fields=["status", "completed_at", "updated_at"])
        if mark_listing_sold and listing.status == ProduceListing.Status.ACTIVE:
            ListingService.mark_sold(inquiry.listing, user)
        _send_sms(
            inquiry.buyer.phone_number,
            f"Ulimi Connect: the farmer confirmed your deal for {inquiry.listing.produce_name} "
            f"({inquiry.listing.reference_code}). You can now rate the farmer in the app.",
        )
        return inquiry


class RatingService:
    @staticmethod
    @transaction.atomic
    def rate(*, inquiry: ListingInquiry, rater, score: int, comment: str = "") -> Rating:
        """Either party rates the other, but only after the farmer confirmed the deal."""
        if inquiry.status != ListingInquiry.Status.COMPLETED:
            raise MarketplaceError("You can only rate after the deal is confirmed as completed.")
        farmer_user = inquiry.listing.farmer.user
        if rater.id == inquiry.buyer_id:
            ratee = farmer_user
        elif farmer_user is not None and rater.id == farmer_user.id:
            ratee = inquiry.buyer
        else:
            raise MarketplacePermissionError("Only the buyer and the farmer in this deal can rate it.")
        if ratee is None:
            raise MarketplaceError("This farmer has no account to rate yet.")
        try:
            score = int(score)
        except (TypeError, ValueError) as exc:
            raise MarketplaceError("Score must be a whole number from 1 to 5.") from exc
        if not 1 <= score <= 5:
            raise MarketplaceError("Score must be a whole number from 1 to 5.")
        if Rating.objects.filter(inquiry=inquiry, rater=rater).exists():
            raise MarketplaceError("You have already rated this deal.")
        rating = Rating.objects.create(
            inquiry=inquiry,
            rater=rater,
            ratee=ratee,
            score=score,
            comment=(comment or "").strip()[:300],
        )
        log_audit_event(
            "marketplace_rating_created",
            rating_id=rating.id,
            inquiry_id=inquiry.id,
            rater_id=rater.id,
            ratee_id=ratee.id,
            score=score,
        )
        return rating

    @staticmethod
    def summary_for(user_id) -> dict:
        stats = Rating.objects.filter(ratee_id=user_id, is_hidden=False).aggregate(
            average=Avg("score"), count=Count("id")
        )
        average = stats["average"]
        return {
            "average": round(float(average), 2) if average is not None else None,
            "count": stats["count"] or 0,
        }

    @staticmethod
    @transaction.atomic
    def hide(rating: Rating, moderator, reason: str) -> Rating:
        reason = (reason or "").strip()
        if not reason:
            raise MarketplaceError("A reason is required to hide a rating.")
        rating.is_hidden = True
        rating.hidden_by = moderator
        rating.hidden_reason = reason
        rating.save(update_fields=["is_hidden", "hidden_by", "hidden_reason"])
        log_audit_event(
            "marketplace_rating_hidden",
            rating_id=rating.id,
            moderator_id=getattr(moderator, "id", None),
        )
        return rating


class BuyerService:
    @staticmethod
    @transaction.atomic
    def register(
        *,
        phone_number: str,
        password: str,
        full_name: str,
        buyer_type: str,
        accepts_terms: bool,
        contact_consent: bool,
        email: str | None = None,
        organisation_name: str = "",
        province: str = "",
        district_text: str = "",
        district=None,
        area: str = "",
    ) -> BuyerProfile:
        """Create a buyer account. The caller must already have verified the phone number by OTP."""
        if not accepts_terms:
            raise MarketplaceError("You must accept the platform terms to register.")
        if not contact_consent:
            raise MarketplaceError(
                "You must agree to share your phone number with farmers you contact."
            )
        if buyer_type not in BuyerProfile.BuyerType.values:
            raise MarketplaceError("Unknown buyer type.")
        user_model = import_module("apps.authentication.models").User
        if user_model.objects.filter(phone_number=phone_number).exists():
            raise MarketplaceError("An account with this phone number already exists.")
        if email and user_model.objects.filter(email__iexact=email).exists():
            raise MarketplaceError("An account with this email address already exists.")

        user = user_model.objects.create_user(
            email=email or None,
            password=password,
            phone_number=phone_number,
            full_name=" ".join(str(full_name or "").split()) or "Buyer",
            role="buyer",
            province=province or "",
            district=district_text or "",
        )
        now = timezone.now()
        profile = BuyerProfile.objects.create(
            user=user,
            buyer_type=buyer_type,
            organisation_name=(organisation_name or "").strip(),
            province=(province or "").strip(),
            district_text=(district_text or "").strip(),
            district=district,
            area=(area or "").strip(),
            terms_accepted_at=now,
            contact_consent_at=now,
        )
        log_audit_event("marketplace_buyer_registered", user_id=user.id, buyer_type=buyer_type)
        return profile
