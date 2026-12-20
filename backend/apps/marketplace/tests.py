"""Marketplace tests: listings, search, buyer contact, ratings, moderation, USSD selling."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import User
from apps.authentication.services import OTPService
from apps.farmers.models import Farmer
from apps.ussd.services import USSDService

from .models import BuyerProfile, ListingInquiry, ListingReport, ProduceListing, Rating
from .services import (
    InquiryService,
    ListingService,
    MarketplaceError,
    MarketplacePermissionError,
    RatingService,
)

SMS_PATH = "apps.notifications.services.SMSService.send"


class MarketplaceFixtureMixin:
    _sequence = 0

    @classmethod
    def _next(cls) -> int:
        MarketplaceFixtureMixin._sequence += 1
        return MarketplaceFixtureMixin._sequence

    def make_user(self, role: str, **extra) -> User:
        n = self._next()
        return User.objects.create_user(
            email=f"user{n}@example.com",
            password="Passw0rd!x",
            phone_number=f"+26097{n:07d}",
            full_name=extra.pop("full_name", f"{role.title()} {n}"),
            role=role,
            **extra,
        )

    def make_farmer(self, *, verified: bool = True, with_user: bool = True, **extra) -> Farmer:
        n = self._next()
        user = self.make_user("farmer", full_name=f"Mary Banda {n}") if with_user else None
        return Farmer.objects.create(
            user=user,
            first_name="Mary",
            last_name="Banda",
            gender="F",
            nrc_number=f"{n:06d}/11/1",
            phone_number=user.phone_number if user else f"+26096{n:07d}",
            province="Lusaka",
            district_text="Chongwe",
            village="Kanakantapa",
            is_verified=verified,
            **extra,
        )

    def make_buyer(self, **extra) -> User:
        user = self.make_user("buyer", full_name=extra.pop("full_name", "Chipo Phiri"))
        BuyerProfile.objects.create(
            user=user,
            buyer_type=extra.pop("buyer_type", BuyerProfile.BuyerType.RESTAURANT),
            organisation_name=extra.pop("organisation_name", "Chipo's Kitchen"),
            province="Lusaka",
            district_text="Lusaka",
            terms_accepted_at=timezone.now(),
            contact_consent_at=timezone.now(),
        )
        return user

    def make_listing(self, farmer: Farmer | None = None, **overrides) -> ProduceListing:
        farmer = farmer or self.make_farmer()
        params = {
            "produce_name": "tomatoes",
            "quantity": "20",
            "unit": ProduceListing.Unit.CRATE,
            "price_zmw": "150",
            "contact_consent": True,
            "created_by": farmer.user,
        }
        params.update(overrides)
        return ListingService.create_listing(farmer=farmer, **params)

    def client_for(self, user: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client


class ListingRulesTests(MarketplaceFixtureMixin, TestCase):
    def test_verified_farmer_can_list_and_location_is_copied_from_profile(self):
        farmer = self.make_farmer()
        listing = self.make_listing(farmer)

        self.assertEqual(listing.status, ProduceListing.Status.ACTIVE)
        self.assertEqual(listing.produce_name, "Tomatoes")
        self.assertEqual(listing.province, "Lusaka")
        self.assertEqual(listing.district_text, "Chongwe")
        self.assertEqual(listing.location_note, "Kanakantapa")
        self.assertTrue(listing.reference_code.startswith("UL-"))
        self.assertIsNotNone(listing.contact_consent_at)
        self.assertTrue(listing.is_open)

    def test_unverified_farmer_cannot_list(self):
        farmer = self.make_farmer(verified=False)
        with self.assertRaisesMessage(MarketplaceError, "verified"):
            self.make_listing(farmer)
        self.assertEqual(ProduceListing.objects.count(), 0)

    def test_listing_requires_contact_consent(self):
        with self.assertRaisesMessage(MarketplaceError, "share your phone number"):
            self.make_listing(contact_consent=False)

    def test_listing_rejects_non_positive_quantity_and_price(self):
        with self.assertRaises(MarketplaceError):
            self.make_listing(quantity="0")
        with self.assertRaises(MarketplaceError):
            self.make_listing(price_zmw="-5")

    def test_quantity_in_kg_only_for_weight_units(self):
        bags = self.make_listing(unit=ProduceListing.Unit.BAG_50KG, quantity="10")
        crates = self.make_listing(unit=ProduceListing.Unit.CRATE, quantity="10")
        self.assertEqual(bags.quantity_kg, Decimal("500"))
        self.assertIsNone(crates.quantity_kg)

    def test_only_owner_can_mark_sold(self):
        listing = self.make_listing()
        stranger = self.make_farmer().user
        with self.assertRaises(MarketplacePermissionError):
            ListingService.mark_sold(listing, stranger)
        ListingService.mark_sold(listing, listing.farmer.user)
        listing.refresh_from_db()
        self.assertEqual(listing.status, ProduceListing.Status.SOLD)
        self.assertIsNotNone(listing.sold_at)

    def test_expire_stale_closes_only_listings_past_expiry(self):
        fresh = self.make_listing()
        stale = self.make_listing()
        ProduceListing.objects.filter(pk=stale.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        self.assertEqual(ListingService.expire_stale(), 1)
        fresh.refresh_from_db()
        stale.refresh_from_db()
        self.assertEqual(fresh.status, ProduceListing.Status.ACTIVE)
        self.assertEqual(stale.status, ProduceListing.Status.EXPIRED)


class ListingSearchApiTests(MarketplaceFixtureMixin, TestCase):
    def setUp(self):
        self.buyer = self.make_buyer()
        self.client = self.client_for(self.buyer)
        self.tomatoes = self.make_listing(produce_name="Tomatoes", price_zmw="150")
        self.maize = self.make_listing(
            produce_name="Maize", unit=ProduceListing.Unit.BAG_50KG, price_zmw="280"
        )

    def _results(self, response):
        data = response.json()
        return data["results"] if isinstance(data, dict) and "results" in data else data

    def test_search_by_text_and_price(self):
        response = self.client.get("/api/v1/marketplace/listings/", {"q": "maize"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["produce_name"] for row in self._results(response)], ["Maize"])

        response = self.client.get("/api/v1/marketplace/listings/", {"max_price": "200"})
        self.assertEqual([row["produce_name"] for row in self._results(response)], ["Tomatoes"])

    def test_search_filters_by_district(self):
        elsewhere = self.make_farmer()
        Farmer.objects.filter(pk=elsewhere.pk).update(district_text="Kafue")
        elsewhere.refresh_from_db()
        self.make_listing(elsewhere, produce_name="Onions")

        response = self.client.get("/api/v1/marketplace/listings/", {"district": "Kafue"})
        self.assertEqual([row["produce_name"] for row in self._results(response)], ["Onions"])

    def test_search_hides_sold_removed_and_expired_listings(self):
        ListingService.mark_sold(self.tomatoes, self.tomatoes.farmer.user)
        ProduceListing.objects.filter(pk=self.maize.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        response = self.client.get("/api/v1/marketplace/listings/")
        self.assertEqual(self._results(response), [])

    def test_listing_never_exposes_farmer_phone_or_full_name(self):
        response = self.client.get(f"/api/v1/marketplace/listings/{self.tomatoes.pk}/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertNotIn(self.tomatoes.farmer.phone_number, body)
        self.assertEqual(response.json()["seller"]["name"], "Mary B.")
        self.assertTrue(response.json()["seller"]["is_verified"])

    def test_listings_require_authentication(self):
        response = APIClient().get("/api/v1/marketplace/listings/")
        self.assertEqual(response.status_code, 401)

    def test_farmer_creates_listing_through_api(self):
        farmer = self.make_farmer()
        response = self.client_for(farmer.user).post(
            "/api/v1/marketplace/listings/",
            {
                "produce_name": "Cabbage",
                "quantity": "40",
                "unit": "EACH",
                "price_zmw": "12.50",
                "share_contact_consent": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        listing = ProduceListing.objects.get(pk=response.json()["id"])
        self.assertEqual(listing.farmer, farmer)
        self.assertEqual(listing.source, ProduceListing.Source.APP)

    def test_buyer_cannot_create_listing(self):
        response = self.client.post(
            "/api/v1/marketplace/listings/",
            {
                "produce_name": "Cabbage",
                "quantity": "40",
                "unit": "EACH",
                "price_zmw": "12.50",
                "share_contact_consent": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_extension_officer_lists_on_behalf_of_farmer(self):
        officer = self.make_user("camp_extension_officer")
        farmer = self.make_farmer()
        response = self.client_for(officer).post(
            "/api/v1/marketplace/listings/",
            {
                "farmer_id": str(farmer.pk),
                "produce_name": "Beans",
                "quantity": "5",
                "unit": "BAG_50KG",
                "price_zmw": "900",
                "share_contact_consent": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        listing = ProduceListing.objects.get(pk=response.json()["id"])
        self.assertEqual(listing.source, ProduceListing.Source.OFFICER)
        self.assertEqual(listing.created_by, officer)


class InquiryAndRatingTests(MarketplaceFixtureMixin, TestCase):
    def setUp(self):
        self.farmer = self.make_farmer()
        self.listing = self.make_listing(self.farmer)
        self.buyer = self.make_buyer()

    def test_inquiry_texts_farmer_and_shares_contacts_both_ways(self):
        with patch(SMS_PATH, return_value=SimpleNamespace(status="SENT")) as send:
            response = self.client_for(self.buyer).post(
                f"/api/v1/marketplace/listings/{self.listing.pk}/inquire/",
                {"message": "Can I collect on Friday?", "quantity_wanted": "5"},
                format="json",
            )

        self.assertEqual(response.status_code, 201, response.content)
        payload = response.json()
        self.assertEqual(payload["farmer_contact"]["phone_number"], self.farmer.phone_number)
        self.assertEqual(payload["buyer_contact"]["phone_number"], self.buyer.phone_number)

        send.assert_called_once()
        to_number, message = send.call_args.args
        self.assertEqual(to_number, self.farmer.phone_number)
        self.assertIn(self.buyer.phone_number, message)
        self.assertIn(self.listing.reference_code, message)
        inquiry = ListingInquiry.objects.get(pk=payload["id"])
        self.assertIsNotNone(inquiry.farmer_notified_at)

    def test_repeat_inquiry_returns_existing_one_without_second_sms(self):
        with patch(SMS_PATH) as send:
            first = InquiryService.create(listing=self.listing, buyer=self.buyer)
            second = InquiryService.create(listing=self.listing, buyer=self.buyer)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(send.call_count, 1)

    def test_failed_sms_does_not_block_inquiry(self):
        with patch(SMS_PATH, side_effect=RuntimeError("gateway down")):
            inquiry = InquiryService.create(listing=self.listing, buyer=self.buyer)
        self.assertEqual(inquiry.status, ListingInquiry.Status.OPEN)
        self.assertIsNone(inquiry.farmer_notified_at)

    def test_unsent_sms_is_not_recorded_as_notified(self):
        for status in ("FAILED", "SKIPPED"):
            with self.subTest(status=status):
                buyer = self.make_buyer()
                with patch(SMS_PATH, return_value=SimpleNamespace(status=status)):
                    inquiry = InquiryService.create(listing=self.listing, buyer=buyer)
                self.assertIsNone(inquiry.farmer_notified_at)

    def test_farmer_cannot_inquire_and_closed_listing_cannot_be_contacted(self):
        other_farmer = self.make_farmer()
        response = self.client_for(other_farmer.user).post(
            f"/api/v1/marketplace/listings/{self.listing.pk}/inquire/", {}, format="json"
        )
        self.assertEqual(response.status_code, 403)

        ListingService.withdraw(self.listing, self.farmer.user)
        with patch(SMS_PATH), self.assertRaisesMessage(MarketplaceError, "no longer available"):
            InquiryService.create(listing=self.listing, buyer=self.buyer)

    def test_inquiries_are_private_to_the_two_parties(self):
        with patch(SMS_PATH):
            inquiry = InquiryService.create(listing=self.listing, buyer=self.buyer)
        outsider = self.make_buyer()

        self.assertEqual(
            self.client_for(outsider).get(f"/api/v1/marketplace/inquiries/{inquiry.pk}/").status_code,
            404,
        )
        self.assertEqual(
            self.client_for(self.farmer.user)
            .get(f"/api/v1/marketplace/inquiries/{inquiry.pk}/")
            .status_code,
            200,
        )

    def test_rating_only_after_farmer_confirms_deal(self):
        with patch(SMS_PATH):
            inquiry = InquiryService.create(listing=self.listing, buyer=self.buyer)
            buyer_client = self.client_for(self.buyer)
            early = buyer_client.post(
                f"/api/v1/marketplace/inquiries/{inquiry.pk}/rate/", {"score": 5}, format="json"
            )
            self.assertEqual(early.status_code, 400)

            # The buyer cannot confirm the deal on the farmer's behalf.
            self.assertEqual(
                buyer_client.post(f"/api/v1/marketplace/inquiries/{inquiry.pk}/complete/").status_code,
                403,
            )
            done = self.client_for(self.farmer.user).post(
                f"/api/v1/marketplace/inquiries/{inquiry.pk}/complete/",
                {"mark_listing_sold": True},
                format="json",
            )
            self.assertEqual(done.status_code, 200, done.content)

            rated = buyer_client.post(
                f"/api/v1/marketplace/inquiries/{inquiry.pk}/rate/",
                {"score": 4, "comment": "Fresh produce"},
                format="json",
            )
            self.assertEqual(rated.status_code, 201, rated.content)
            again = buyer_client.post(
                f"/api/v1/marketplace/inquiries/{inquiry.pk}/rate/", {"score": 1}, format="json"
            )
            self.assertEqual(again.status_code, 400)

        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, ProduceListing.Status.SOLD)
        rating = Rating.objects.get()
        self.assertEqual(rating.ratee, self.farmer.user)
        self.assertEqual(RatingService.summary_for(self.farmer.user_id), {"average": 4.0, "count": 1})

    def test_outsider_cannot_rate_and_hidden_ratings_leave_the_average(self):
        with patch(SMS_PATH):
            inquiry = InquiryService.create(listing=self.listing, buyer=self.buyer)
            InquiryService.complete(inquiry, self.farmer.user)
        with self.assertRaises(MarketplacePermissionError):
            RatingService.rate(inquiry=inquiry, rater=self.make_buyer(), score=1)

        rating = RatingService.rate(inquiry=inquiry, rater=self.buyer, score=1)
        RatingService.hide(rating, self.make_user("moderator"), "Abusive comment")
        self.assertEqual(RatingService.summary_for(self.farmer.user_id), {"average": None, "count": 0})


class ModerationTests(MarketplaceFixtureMixin, TestCase):
    def setUp(self):
        self.listing = self.make_listing()
        self.moderator = self.make_user("moderator")
        self.buyer = self.make_buyer()

    def test_report_then_moderator_removes_listing_and_farmer_is_told(self):
        reported = self.client_for(self.buyer).post(
            f"/api/v1/marketplace/listings/{self.listing.pk}/report/",
            {"reason": "FAKE", "details": "Phone is off"},
            format="json",
        )
        self.assertEqual(reported.status_code, 201, reported.content)

        queue = self.client_for(self.moderator).get("/api/v1/marketplace/reports/")
        self.assertEqual(queue.status_code, 200)
        rows = queue.json()
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual(len(rows), 1)

        with patch(SMS_PATH) as send:
            removed = self.client_for(self.moderator).post(
                f"/api/v1/marketplace/listings/{self.listing.pk}/remove/",
                {"reason": "Fake listing"},
                format="json",
            )
        self.assertEqual(removed.status_code, 200, removed.content)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, ProduceListing.Status.REMOVED)
        self.assertEqual(self.listing.removed_by, self.moderator)
        self.assertEqual(ListingReport.objects.get().status, ListingReport.Status.UPHELD)
        send.assert_called_once()
        self.assertIn("Fake listing", send.call_args.args[1])

        # Removed listings disappear for buyers.
        gone = self.client_for(self.buyer).get(f"/api/v1/marketplace/listings/{self.listing.pk}/")
        self.assertEqual(gone.status_code, 403)

    def test_only_staff_can_remove_or_see_reports(self):
        self.assertEqual(
            self.client_for(self.buyer)
            .post(f"/api/v1/marketplace/listings/{self.listing.pk}/remove/", {"reason": "x"}, format="json")
            .status_code,
            403,
        )
        self.assertEqual(self.client_for(self.buyer).get("/api/v1/marketplace/reports/").status_code, 403)

    def test_removal_requires_a_reason_and_can_be_restored(self):
        with self.assertRaises(MarketplaceError):
            ListingService.remove(self.listing, self.moderator, "  ")
        with patch(SMS_PATH):
            ListingService.remove(self.listing, self.moderator, "Duplicate")
        ListingService.restore(self.listing, self.moderator)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, ProduceListing.Status.ACTIVE)
        self.assertEqual(self.listing.removal_reason, "")


class BuyerSignupTests(MarketplaceFixtureMixin, TestCase):
    PHONE = "+260971234567"

    def setUp(self):
        cache.clear()
        self.payload = {
            "phone_number": self.PHONE,
            "full_name": "Lusaka Girls School",
            "buyer_type": "SCHOOL",
            "organisation_name": "Lusaka Girls School",
            "province": "Lusaka",
            "district": "Lusaka",
            "accepts_terms": True,
            "share_contact_consent": True,
        }

    def _post(self, payload=None):
        return APIClient().post(
            "/api/v1/marketplace/buyers/signup/", payload or self.payload, format="json"
        )

    def test_signup_requires_verified_phone(self):
        response = self._post()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(phone_number=self.PHONE).exists())

    def test_signup_creates_buyer_with_consent_timestamps(self):
        OTPService.mark_signup_phone_verified(self.PHONE)
        OTPService.cache_signup_password(self.PHONE, "Str0ng!Passw0rd")

        response = self._post()
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(phone_number=self.PHONE)
        self.assertEqual(user.role, "buyer")
        self.assertTrue(user.check_password("Str0ng!Passw0rd"))
        profile = user.buyer_profile
        self.assertEqual(profile.buyer_type, BuyerProfile.BuyerType.SCHOOL)
        self.assertIsNotNone(profile.terms_accepted_at)
        self.assertIsNotNone(profile.contact_consent_at)

    def test_signup_refused_without_terms_or_consent(self):
        for field in ("accepts_terms", "share_contact_consent"):
            OTPService.mark_signup_phone_verified(self.PHONE)
            OTPService.cache_signup_password(self.PHONE, "Str0ng!Passw0rd")
            response = self._post({**self.payload, field: False})
            self.assertEqual(response.status_code, 400, field)
        self.assertFalse(User.objects.filter(phone_number=self.PHONE).exists())


class UssdSellingTests(MarketplaceFixtureMixin, TestCase):
    """A farmer on a basic phone posts and closes a listing through the USSD menu."""

    PIN = "4321"

    def setUp(self):
        cache.clear()
        self.farmer = self.make_farmer(pin_hash=make_password(self.PIN), is_default_pin=False)
        self.login = f"1*{self.farmer.phone_number}*{self.PIN}"
        self.session = "sess-1"

    def _dial(self, text: str) -> str:
        return USSDService.handle(self.session, self.farmer.phone_number, text)

    def _login(self):
        self._dial("")
        self._dial("1")
        self._dial(f"1*{self.farmer.phone_number}")
        return self._dial(self.login)

    def test_main_menu_offers_selling_not_vouchers(self):
        menu = self._login()
        self.assertTrue(menu.startswith("CON "))
        self.assertIn("1 Sell produce", menu)
        self.assertIn("2 My listings", menu)
        self.assertNotIn("oucher", menu)
        self.assertNotIn("FISP", menu)

    def test_farmer_posts_listing_step_by_step(self):
        self._login()
        self.assertIn("1 Maize", self._dial(f"{self.login}*1"))
        self.assertIn("How much Tomatoes", self._dial(f"{self.login}*1*2"))
        self.assertIn("Unit", self._dial(f"{self.login}*1*2*15"))
        self.assertIn("Price in ZMW per crate", self._dial(f"{self.login}*1*2*15*3"))
        confirm = self._dial(f"{self.login}*1*2*15*3*120")
        self.assertIn("Buyers will get your phone number", confirm)
        self.assertEqual(ProduceListing.objects.count(), 0)

        done = self._dial(f"{self.login}*1*2*15*3*120*1")
        self.assertTrue(done.startswith("END Listing UL-"), done)
        listing = ProduceListing.objects.get()
        self.assertEqual(listing.farmer, self.farmer)
        self.assertEqual(listing.produce_name, "Tomatoes")
        self.assertEqual(listing.quantity, Decimal("15"))
        self.assertEqual(listing.unit, ProduceListing.Unit.CRATE)
        self.assertEqual(listing.price_zmw, Decimal("120"))
        self.assertEqual(listing.source, ProduceListing.Source.USSD)

    def test_farmer_can_type_a_produce_name_and_cancel(self):
        self._login()
        self.assertIn("How much Sweet Potatoes", self._dial(f"{self.login}*1*sweet potatoes"))
        cancelled = self._dial(f"{self.login}*1*sweet potatoes*8*1*30*2")
        self.assertEqual(cancelled, "END Listing cancelled.")
        self.assertEqual(ProduceListing.objects.count(), 0)

    def test_unverified_farmer_is_told_to_contact_officer(self):
        Farmer.objects.filter(pk=self.farmer.pk).update(is_verified=False)
        self._login()
        self.assertIn("not verified", self._dial(f"{self.login}*1"))

    def test_farmer_marks_listing_sold_from_my_listings(self):
        listing = self.make_listing(self.farmer, produce_name="Maize", unit="BAG_50KG", quantity="10", price_zmw="250")
        self._login()
        overview = self._dial(f"{self.login}*2")
        self.assertIn("1 Maize 10 50 kg bag K250", overview)
        self.assertIn(listing.reference_code, self._dial(f"{self.login}*2*1"))
        done = self._dial(f"{self.login}*2*1*1")
        self.assertEqual(done, f"END Listing {listing.reference_code} marked as sold.")
        listing.refresh_from_db()
        self.assertEqual(listing.status, ProduceListing.Status.SOLD)
