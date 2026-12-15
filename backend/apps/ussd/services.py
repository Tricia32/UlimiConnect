"""
USSD business logic (Africa's Talking). Views must delegate here only.
"""

from __future__ import annotations

import re
import logging
from decimal import Decimal
from typing import Any
from django.db import transaction
from django.contrib.auth.hashers import check_password
from django.utils import timezone

from apps.farmers.models import Farmer
from apps.farmers.services import FarmerService
from apps.marketplace import ussd as listing_text
from apps.marketplace.models import ProduceListing
from apps.marketplace.services import ListingService, MarketplaceError
from apps.notifications.services import NotificationService
from apps.payments.services import IdempotencyService

from . import session as ussd_session
from django.utils import translation
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)
def _con(msg: str) -> str:
    return f"CON {msg}"


def _end(msg: str) -> str:
    return f"END {msg}"


def _fmt_date(val) -> str:
    if val is None:
        return "—"
    if hasattr(val, "isoformat"):
        if hasattr(val, "hour"):
            d = (
                val.astimezone(timezone.get_current_timezone())
                if getattr(val, "tzinfo", None)
                else val
            )
            return d.strftime("%Y-%m-%d")
        return val.isoformat()
    return str(val)


def _fmt_zmw(x) -> str:
    if x is None:
        return "0.00"
    d = x if isinstance(x, Decimal) else Decimal(str(x))
    return f"{d.quantize(Decimal('0.01'))}"


class USSDAuthService:
    @staticmethod
    def verify_pin(farmer_id, entered_pin: str) -> bool:
        farmer = (
            Farmer.all_objects.filter(id=farmer_id, is_deleted=False)
            .only("id", "pin_hash", "is_default_pin", "ussd_locked")
            .first()
        )
        if not farmer or not farmer.pin_hash or not (entered_pin or "").strip():
            return False

        if check_password(entered_pin, farmer.pin_hash):
            return True

        if farmer.pin_hash.startswith("$2"):
            try:
                import bcrypt
            except ModuleNotFoundError:
                logger.debug("bcrypt not available for legacy USSD PIN hash")
                return False

            try:
                return bcrypt.checkpw(
                    entered_pin.encode("utf-8"), farmer.pin_hash.encode("utf-8")
                )
            except (ValueError, TypeError) as e:
                logger.debug("verify_pin bcrypt error: %s", e)
                return False

        return False

    @staticmethod
    @transaction.atomic
    def change_pin(farmer_id, new_pin: str) -> None:
        from django.contrib.auth.hashers import make_password

        hashed = make_password(new_pin)
        Farmer.objects.filter(pk=farmer_id, is_deleted=False).update(
            pin_hash=hashed,
            is_default_pin=False,
        )

    @staticmethod
    @transaction.atomic
    def lock_account(farmer_id) -> None:
        Farmer.objects.filter(pk=farmer_id, is_deleted=False).update(ussd_locked=True)
        farmer = (
            Farmer.all_objects.filter(pk=farmer_id)
            .select_related("registered_by")
            .first()
        )
        if not farmer:
            return
        body_farmer = (
            "Your Ulimi Connect USSD account was locked after repeated incorrect PINs."
        )
        if farmer.phone_number:
            NotificationService.send_sms(farmer.phone_number, body_farmer)
        ceo = farmer.registered_by
        if ceo and getattr(ceo, "phone_number", None):
            NotificationService.send_sms(
                ceo.phone_number,
                f"Ulimi Connect: USSD lockout for farmer {farmer.nrc_number} / {farmer.first_name} {farmer.last_name}.",
            )


class USSDService:
    """Build AT `CON` / `END` responses from the accumulated `*`-separated path."""

    @classmethod
    def handle(cls, session_id: str, phone_number: str, text: str) -> str:
        parts = ussd_session.parse_steps(text)
        st: dict[str, Any] = ussd_session.load_state(session_id)
        for k, v in ussd_session.default_session().items():
            st.setdefault(k, v)
        st.setdefault("post_pin_menu_continue", False)
        st.setdefault("change_pin_stage", None)
        st.setdefault("ch_pin_new", None)

        if st.get("locked"):
            ussd_session.save_state(session_id, st)
            return _end(
                _("Account locked. Contact your\nCamp Extension Officer for help.")
            )

        # activate preferred language for this session so gettext uses it
        if st.get("language"):
            translation.activate(st.get("language"))

        if st.get("is_authenticated"):
            out = cls._post_auth(
                session_id, phone_number, parts, st
            )
        else:
            out = cls._pre_auth(
                session_id, phone_number, parts, st
            )
        ussd_session.save_state(session_id, st)
        return out

    @classmethod
    def _pre_auth(cls, session_id, phone: str, parts: list[str], st: dict) -> str:
        st.pop("is_authenticated", None)
        st["is_authenticated"] = False

        if (
            st.get("post_pin_menu_continue")
            and len(parts) >= 6
            and parts[-1] == "1"
        ):
            st["is_authenticated"] = True
            st["post_pin_menu_continue"] = False
            st["awaiting_new_pin"] = False
            st["new_pin_buffer"] = None
            if st.get("farmer_id"):
                ussd_session.reset_server_pin_attempts(st["farmer_id"])
            return _con(cls._main_menu_text(session_id, st))
        n = len(parts)
        if n == 0:
            return _con(
                _(
                    "Welcome to Ulimi Connect\n"
                    "Please select language:\n"
                    "1 English\n"
                    "2 Bemba\n"
                    "3 Nyanja\n"
                    "4 Tonga"
                )
            )

        if n == 1:
            if parts[0] not in ("1", "2", "3", "4"):
                return _con(
                    _(
                        "Invalid choice.\n"
                        "Welcome to Ulimi Connect\n"
                        "Please select language:\n"
                        "1 English\n2 Bemba\n3 Nyanja\n4 Tonga"
                    )
                )
            st["language"] = {"1": "en", "2": "bem", "3": "nya", "4": "ton"}[parts[0]]
            # Activate the chosen language immediately so the following
            # response (in the same request) is returned in the selected locale.
            translation.activate(st["language"])
            return _con(_("Please enter your registered phone number."))

        if n == 2:
            try:
                registered_phone = FarmerService._normalize_zambian_phone(parts[1])
            except ValueError:
                return _end(_("Invalid phone number. Please dial again."))
            try:
                farmer = Farmer.objects.only("id", "ussd_locked", "pin_hash").get(
                    phone_number=registered_phone, is_deleted=False
                )
            except (Farmer.DoesNotExist, Farmer.MultipleObjectsReturned):
                farmer = None
            if not farmer:
                ussd_session.delete_state(session_id)
                return _end(
                    _(
                        "Phone number not found. Contact your\n"
                        "Camp Extension Officer to register."
                    )
                )
            st["farmer_id"] = str(farmer.id)
            st["language"] = st.get("language") or "en"
            if farmer.ussd_locked or st.get("locked"):
                st["locked"] = True
                return _end(
                    _("Account locked. Contact your\nCamp Extension Officer for help.")
                )
            if not farmer.pin_hash:
                ussd_session.delete_state(session_id)
                return _end(_("PIN not set. Contact your\nCamp Extension Officer."))
            try:
                Farmer.objects.filter(pk=farmer.id).update(
                    preferred_language=st.get("language") or "en"
                )
            except Exception:  # noqa: BLE001
                logger.debug("Could not store preferred_language", exc_info=True)
            return _con(_("Please enter your PIN:"))

        if n == 3 and not st.get("awaiting_new_pin"):
            pid = st.get("farmer_id")
            pin = parts[2]
            farmer = Farmer.all_objects.filter(pk=pid, is_deleted=False).first()
            if not farmer:
                ussd_session.delete_state(session_id)
                return _end("Session error. Please dial again.")
            if farmer.ussd_locked:
                st["locked"] = True
                return _end(_("Account locked. Contact your\nCamp Extension Officer for help."))
            if not USSDAuthService.verify_pin(pid, pin):
                st["pin_attempts"] = int(st.get("pin_attempts") or 0) + 1
                n_attempts = ussd_session.incr_server_pin_attempts(pid)
                n_attempts = max(n_attempts, st["pin_attempts"])
                if n_attempts >= 3 or st["pin_attempts"] >= 3:
                    USSDAuthService.lock_account(pid)
                    ussd_session.delete_state(session_id)
                    return _end(_("Account locked. Contact your\nCamp Extension Officer for help."))
                ussd_session.delete_state(session_id)
                return _end(_("Incorrect PIN. Please try again."))
            ussd_session.reset_server_pin_attempts(pid)
            st["pin_attempts"] = 0
            if farmer.is_default_pin:
                st["awaiting_new_pin"] = True
                return _con(_("Your PIN must be changed.\nPlease enter a new PIN:"))
            st["is_authenticated"] = True
            ussd_session.reset_server_pin_attempts(pid)
            return _con(cls._main_menu_text(session_id, st))

        if st.get("awaiting_new_pin") and n == 4:
            st["new_pin_buffer"] = parts[3]
            return _con("Please confirm your new PIN:")

        if st.get("awaiting_new_pin") and n == 5:
            new_p = st.get("new_pin_buffer")
            cfm = parts[4]
            if not new_p or not re.match(r"^\d{4}$", new_p) or not re.match(
                r"^\d{4}$", cfm
            ):
                ussd_session.delete_state(session_id)
                return _end("PINs did not match.\nPlease dial *123*4# and try again.")
            if new_p != cfm:
                ussd_session.delete_state(session_id)
                return _end("PINs did not match.\nPlease dial *123*4# and try again.")
            fid = st.get("farmer_id")
            if not fid:
                ussd_session.delete_state(session_id)
                return _end("Session error. Please dial again.")
            USSDAuthService.change_pin(fid, cfm)
            st["awaiting_new_pin"] = False
            st["new_pin_buffer"] = None
            st["post_pin_menu_continue"] = True
            st["is_authenticated"] = False
            return _con(_("PIN changed successfully.\nPress 1 to continue."))

        ussd_session.delete_state(session_id)
        return _end(_("Session expired. Please start again."))

    @staticmethod
    def _main_menu_text(_session_id: str, st: dict) -> str:
        name = "Farmer"
        if st.get("farmer_id"):
            f = Farmer.all_objects.filter(pk=st["farmer_id"]).first()
            if f:
                name = f.first_name or "Farmer"
        welcome = _("Welcome, %(name)s") % {"name": name}
        menu = _(
            "1 Sell produce\n"
            "2 My listings\n"
            "3 Market prices\n"
            "4 Check payment status\n"
            "5 Change PIN\n"
            "6 Help"
        )
        return f"{welcome}\n{menu}"

    @classmethod
    def _post_auth(
        cls, session_id, phone, parts: list[str], st: dict
    ) -> str:
        if len(parts) < 3:
            ussd_session.delete_state(session_id)
            return _end("Session error. Please dial again.")
        nav = parts[3:]
        if nav and nav[-1] == "0":
            return _con(cls._main_menu_text(session_id, st))
        if not nav:
            return _con(cls._main_menu_text(session_id, st))

        for i in range(len(nav) - 2, -1, -1):
            if nav[i] == "0":
                nav = nav[i + 1:]
                break

        st["change_pin_stage"] = st.get("change_pin_stage")
        st["ch_pin_new"] = st.get("ch_pin_new")

        if st.get("change_pin_stage") is not None and nav[0] == "5":
            return cls._flow_change_pin(session_id, st, parts, nav)

        top = nav[0]
        if top == "1":
            return cls._sell(session_id, st, nav)
        if top == "2":
            return cls._my_listings(session_id, st, nav)
        if top == "3":
            return cls._market_prices(st, nav)
        if top == "4":
            return cls._payment(st, nav)
        if top == "5":
            return cls._flow_change_pin(session_id, st, parts, nav)
        if top == "6":
            return cls._help(st, nav)
        return _con(_("Invalid option.\n") + cls._main_menu_text(session_id, st))

    @classmethod
    def _sell(cls, session_id, st: dict, nav: list[str]) -> str:
        """Post a listing from a basic phone: produce, quantity, unit, price, confirm."""
        fid = st.get("farmer_id")
        if not fid:
            return _end("Session error.")
        farmer = Farmer.all_objects.filter(pk=fid, is_deleted=False).first()
        if not farmer:
            return _end("Session error.")
        if not farmer.is_verified:
            return _end(
                _("Your profile is not verified yet.\nContact your Camp Extension Officer.")
            )

        produce_prompt = _("Sell produce\nChoose or type the name:\n") + listing_text.produce_menu()
        if len(nav) == 1:
            return _con(produce_prompt)

        produce = listing_text.resolve_produce(nav[1])
        if not produce:
            return _end(_("Produce not recognised. Please dial again."))
        if len(nav) == 2:
            return _con(_("How much %(produce)s?\nEnter a number:") % {"produce": produce})

        quantity = listing_text.parse_amount(nav[2])
        if quantity is None:
            return _end(_("Quantity must be a number. Please dial again."))
        if len(nav) == 3:
            return _con(_("Unit:\n") + listing_text.unit_menu())

        unit = listing_text.resolve_unit(nav[3])
        if not unit:
            return _end(_("Unit not recognised. Please dial again."))
        unit_label = ProduceListing.Unit(unit).label
        if len(nav) == 4:
            return _con(_("Price in ZMW per %(unit)s:") % {"unit": unit_label})

        price = listing_text.parse_amount(nav[4])
        if price is None:
            return _end(_("Price must be a number. Please dial again."))
        if len(nav) == 5:
            return _con(
                _(
                    "%(produce)s %(quantity)s %(unit)s at K%(price)s each.\n"
                    "Buyers will get your phone number.\n"
                    "1 Post\n2 Cancel"
                )
                % {"produce": produce, "quantity": quantity, "unit": unit_label, "price": price}
            )

        if len(nav) == 6 and nav[5] == "1":
            try:
                listing = ListingService.create_listing(
                    farmer=farmer,
                    produce_name=produce,
                    quantity=quantity,
                    unit=unit,
                    price_zmw=price,
                    contact_consent=True,
                    created_by=farmer.user,
                    source=ProduceListing.Source.USSD,
                )
            except MarketplaceError as exc:
                ussd_session.delete_state(session_id)
                return _end(str(exc))
            ussd_session.delete_state(session_id)
            return _end(
                _("Listing %(ref)s posted.\nBuyers will call or SMS you.")
                % {"ref": listing.reference_code}
            )
        ussd_session.delete_state(session_id)
        return _end(_("Listing cancelled."))

    @classmethod
    def _my_listings(cls, session_id, st: dict, nav: list[str]) -> str:
        fid = st.get("farmer_id")
        if not fid:
            return _end("Session error.")
        farmer = Farmer.all_objects.filter(pk=fid, is_deleted=False).first()
        if not farmer:
            return _end("Session error.")
        listings = listing_text.open_listings_for(farmer)
        if not listings:
            return _con(_("You have no open listings.\n\n0 Back"))

        if len(nav) == 1:
            lines = [_("My listings")]
            for index, listing in enumerate(listings, start=1):
                lines.append(
                    f"{index} {listing_text.listing_line(listing)} "
                    f"({listing_text.open_inquiry_count(listing)})"
                )
            lines.append(_("0 Back"))
            return _con("\n".join(lines))

        if not nav[1].isdigit() or not 1 <= int(nav[1]) <= len(listings):
            return _con(_("Invalid option.\nUse 0 to go back."))
        listing = listings[int(nav[1]) - 1]

        if len(nav) == 2:
            return _con(
                _(
                    "%(line)s\nRef %(ref)s\nBuyers interested: %(count)s\n"
                    "1 Mark as sold\n2 Remove listing\n0 Back"
                )
                % {
                    "line": listing_text.listing_line(listing),
                    "ref": listing.reference_code,
                    "count": listing_text.open_inquiry_count(listing),
                }
            )

        if len(nav) == 3 and nav[2] in ("1", "2"):
            try:
                if nav[2] == "1":
                    ListingService.mark_sold(listing, farmer)
                    message = _("Listing %(ref)s marked as sold.")
                else:
                    ListingService.withdraw(listing, farmer)
                    message = _("Listing %(ref)s removed.")
            except MarketplaceError as exc:
                ussd_session.delete_state(session_id)
                return _end(str(exc))
            ussd_session.delete_state(session_id)
            return _end(message % {"ref": listing.reference_code})
        return _con(_("Invalid option.\nUse 0 to go back."))

    @classmethod
    def _market_prices(cls, st: dict, nav: list[str]) -> str:
        fid = st.get("farmer_id")
        if not fid:
            return _end("Session error.")
        if len(nav) == 1:
            from apps.market_prices.models import MarketPrice

            latest: dict[str, MarketPrice] = {}
            for price in MarketPrice.objects.filter(is_active=True).order_by("-recorded_at")[:60]:
                latest.setdefault(price.commodity, price)
            if not latest:
                return _con(_("No market prices available yet.\n\n0 Back"))
            lines = [_("Market prices (ZMW)")]
            for price in list(latest.values())[:5]:
                lines.append(
                    f"{price.get_commodity_display()}: {_fmt_zmw(price.price_zmw)} / {price.get_unit_display()}"
                )
            lines.append(_("0 Back"))
            return _con("\n".join(lines))
        if len(nav) == 2 and nav[1] == "0":
            return _con(cls._main_menu_text("", st))
        return _con(_("Invalid option.\nUse 0 to go back."))

    @classmethod
    def _payment(cls, st: dict, nav: list[str]) -> str:
        fid = st.get("farmer_id")
        if not fid:
            return _end("Session error.")
        if len(nav) == 1:
            rec = IdempotencyService.get_latest_by_farmer(fid)
            if not rec:
                return _end(_("No payment record found."))
            reference = (rec.provider_reference or str(rec.id))[:12]
            dt = _fmt_date(rec.created_at)
            st_line = _(
                "Your payment\n"
                "Ref: %(reference)s\n"
                "Amount: ZMW %(amount)s\n"
                "Status: %(status)s\n"
                "Date: %(date)s\n"
            ) % {
                "reference": reference,
                "amount": _fmt_zmw(rec.amount),
                "status": rec.status,
                "date": dt,
            }
            if rec.status == "FAILED" and (rec.failure_reason or "").strip():
                st_line += _(
                    "Payment failed: %(reason)s"
                ) % {"reason": rec.failure_reason}
            st_line += _("\n0 Back")
            return _con(st_line)
        if len(nav) == 2 and nav[1] == "0":
            return _con(cls._main_menu_text("", st))
        return _con(_("Invalid option.\nUse 0 to go back."))

    @classmethod
    def _help(cls, st: dict, nav: list[str]) -> str:
        if len(nav) == 1:
            return _con(_("Ulimi Connect Help\n1 Contact your extension officer\n2 How selling works\n3 About Ulimi Connect\n0 Back"))
        if len(nav) == 2 and nav[0] == "6":
            if nav[1] == "0":
                return _con(cls._main_menu_text("", st))
            if nav[1] == "1":
                return _con(
                    _("Support: contact your Camp\nExtension Officer (CEO).\n\n0 Back")
                )
            if nav[1] == "2":
                return _con(_("Post what you have. Buyers call or SMS you. You agree price and delivery yourselves.\n\n0 Back"))
            if nav[1] == "3":
                return _end(
                    _("Ulimi Connect links smallholder farmers directly with buyers.")
                )
        if len(nav) == 3 and nav[0] == "6" and nav[2] == "0":
            return _con(_("Ulimi Connect Help\n1 Contact your extension officer\n2 How selling works\n3 About Ulimi Connect\n0 Back"))
        return _con(_("Invalid option.\nUlimi Connect Help\n0 Back"))

    @classmethod
    def _flow_change_pin(
        cls, session_id, st, parts, nav: list[str]
    ) -> str:
        st["change_pin_stage"] = st.get("change_pin_stage")
        st["ch_pin_new"] = st.get("ch_pin_new")
        fid = st.get("farmer_id")
        if not fid:
            return _end(_("Session error."))

        if len(nav) == 1 and nav[0] == "5":
            st["change_pin_stage"] = "c"
            st["ch_pin_new"] = None
            return _con(_("Please enter your current PIN:"))

        if len(nav) == 2 and nav[0] == "5" and st.get("change_pin_stage") == "c":
            if not USSDAuthService.verify_pin(fid, nav[1]):
                ussd_session.delete_state(session_id)
                return _end(_("Incorrect PIN. Please dial again."))
            st["change_pin_stage"] = "n"
            return _con(_("Please enter a new 4 digit PIN:"))

        if len(nav) == 3 and nav[0] == "5" and st.get("change_pin_stage") == "n":
            p = nav[2]
            if not re.match(r"^\d{4}$", p):
                ussd_session.delete_state(session_id)
                return _end(_("Invalid PIN. Dial again."))
            st["ch_pin_new"] = p
            st["change_pin_stage"] = "f"
            return _con(_("Please confirm your new PIN:"))

        if len(nav) == 4 and nav[0] == "5" and st.get("change_pin_stage") == "f":
            if nav[3] != st.get("ch_pin_new"):
                ussd_session.delete_state(session_id)
                return _end(_("PINs did not match. Dial *123*4# to try again."))
            USSDAuthService.change_pin(fid, nav[3])
            st["change_pin_stage"] = None
            st["ch_pin_new"] = None
            ussd_session.delete_state(session_id)
            return _end(_("PIN changed successfully."))
        st["change_pin_stage"] = None
        st["ch_pin_new"] = None
        return _con(
            _("Change PIN — use main menu option 5.\n") + cls._main_menu_text("", st)
        )
