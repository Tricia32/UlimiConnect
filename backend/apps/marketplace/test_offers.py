from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from apps.deliveries.models import Delivery
from apps.market_prices.models import MarketPrice
from apps.farmers.services import FarmerService
from .tests import MarketplaceFixtureMixin
from .models import ListingInquiry


@patch("apps.notifications.services.SMSService.send")
class OfferTests(MarketplaceFixtureMixin, TestCase):
    def setUp(self):
        self.seller = self.make_farmer()
        self.lot = self.make_listing(self.seller, unit="MEDA", quantity="10")
        self.buyer = self.make_buyer()
        self.driver = self.make_user("driver")
        self.today = timezone.localdate().isoformat()
        self.api = APIClient()
        self.path = f"listings/{self.lot.pk}/inquire/"
        self.offer = dict(offer_price="135", pickup_date=self.today, destination="Market")

    def call(self, user, path, data=None, code=200):
        self.api.force_authenticate(user)
        url = "/api/v1/marketplace/" + path
        result = self.api.get(url) if data is None else self.api.post(url, data, format="json")
        self.assertEqual(result.status_code, code, result.data)
        return result.data

    def test_transport_and_receipt(self, sms):
        first = self.call(self.buyer, self.path, self.offer, 201)
        rival = self.call(
            self.make_buyer(), self.path, {**self.offer, "offer_price": "125", "destination": ""}, 201
        )
        self.assertEqual(rival["terms"]["options"][0]["net"], "1250.00")
        self.call(self.buyer, "loads/", code=403)
        load = self.call(self.driver, "loads/")[0]
        self.assertNotIn("offer_price", load)
        self.assertNotIn("buyer_contact", load)
        quote = self.call(self.driver, "loads/", {"inquiry": first["id"], "fee": "150"}, 201)
        path = f'inquiries/{first["id"]}/'
        owner = self.seller.user
        self.assertEqual(self.call(owner, path)["terms"]["options"][0]["net"], "1200.00")
        self.call(self.buyer, path + "accept/", {"quote": quote["id"]}, 403)
        self.call(owner, path + "accept/", {}, 400)
        self.call(owner, path + "complete/", {}, 400)
        self.call(owner, path + "accept/", {"quote": quote["id"]})
        self.call(owner, path + "accept/", {"quote": quote["id"]}, 400)
        self.assertEqual(ListingInquiry.objects.get(pk=rival["id"]).status, "DECLINED")
        trip = Delivery.objects.get()
        self.assertEqual(trip.driver, self.driver)
        self.assertEqual(trip.transport_cost_zmw, Decimal("150"))
        self.call(self.buyer, path + "receive/", {}, 400)
        self.api.force_authenticate(self.driver)
        for state in ["COLLECTED", "IN_TRANSIT", "DELIVERED"]:
            self.assertEqual(
                self.api.post(f"/api/v1/deliveries/{trip.pk}/status/", {"status": state}).status_code, 200
            )
        self.call(self.buyer, path + "receive/", {})
        self.call(owner, path + "complete/", {})
        self.call(owner, path + "rate/", {"score": 5}, 201)
        self.lot.refresh_from_db()
        self.assertEqual(self.lot.status, "SOLD")

    def test_self_collection_and_guardrails(self, sms):
        self.call(
            self.buyer,
            self.path,
            {**self.offer, "pickup_date": str(timezone.localdate() - timedelta(days=1))},
            400,
        )
        self.call(self.buyer, self.path, {**self.offer, "quantity_wanted": 11}, 400)
        result = self.call(self.buyer, self.path, {**self.offer, "destination": ""}, 201)
        path = f'inquiries/{result["id"]}/'
        self.call(self.seller.user, path + "respond/", {}, 400)
        self.call(self.seller.user, path + "accept/", {})
        self.assertFalse(Delivery.objects.exists())
        self.call(self.buyer, path + "receive/", {})
        self.call(self.seller.user, path + "complete/", {})

    def test_comparable_prices(self, sms):
        for price, unit in [(250, "50KG_BAG"), (5, "PER_KG"), (75, "MEDA")]:
            MarketPrice.objects.create(
                commodity="MAIZE",
                source="FARM",
                district="Chongwe",
                price_zmw=price,
                unit=unit,
                season="2026",
            )
        cards = FarmerService.build_market_prices_payload(self.seller.user)["results"]
        self.assertEqual(len(cards), 2)
        bag = next(c for c in cards if "50 kg" in c["unit"])
        self.assertEqual(bag["history"], [250, 250])
        self.assertEqual(bag["variance"], "+0.0%")

    def test_basic_phone_offers(self, sms):
        from apps.ussd.services import USSDService

        data = self.call(self.buyer, self.path, {**self.offer, "destination": ""}, 201)
        st = {"farmer_id": str(self.seller.pk)}
        self.assertIn("1350.00", USSDService._offers(st, ["7"]))
        self.assertIn("Collection agreed", USSDService._offers(st, ["7", "1"]))
        self.call(self.buyer, f'inquiries/{data["id"]}/receive/', {})
        self.assertIn("Confirm sale", USSDService._offers(st, ["7"]))
        self.assertIn("Sale complete", USSDService._offers(st, ["7", "1"]))

    def test_basic_phone_harvest_and_pickup(self, sms):
        from django.utils import translation
        from apps.ussd.services import USSDService

        st = {"farmer_id": str(self.seller.pk)}
        with translation.override("bem"):
            self.assertIn("Imitengo", USSDService._main_menu_text("test", st))
        nav = ["1", "6", "10", "6", "125", "3", timezone.localdate().strftime("%d%m%Y"), "1"]
        self.assertIn("posted", USSDService._sell("test", st, nav))
        self.assertIn("Beans", USSDService._transport(st, ["8"]))
        self.assertIn("Pickup requested", USSDService._transport(st, ["8", "2", "Market", "1"]))
        self.assertEqual(Delivery.objects.get().unit, "meda (5 L)")

    def test_meeting_point_and_offer_after_contact(self, sms):
        owner = self.seller.user
        lot_data = {
            "produce_name": "Beans",
            "quantity": "10",
            "unit": "MEDA",
            "price_zmw": "125",
            "share_contact_consent": True,
            "meeting_lat": "-9.345000",
        }
        self.call(owner, "listings/", lot_data, 400)
        lot = self.call(owner, "listings/", {**lot_data, "meeting_lng": "28.730000"}, 201)
        self.assertEqual(lot["meeting_lng"], "28.730000")
        path = f'listings/{lot["id"]}/inquire/'
        self.call(self.buyer, path, {}, 201)
        offer = self.call(self.buyer, path, self.offer, 201)
        self.assertEqual(offer["terms"]["gross"], "1350.00")
        self.assertEqual(len(self.call(self.driver, "loads/")), 1)
        self.call(self.buyer, path, self.offer, 400)

    def test_wrong_quote_and_cancellation(self, sms):
        from django.core.management import call_command
        from io import StringIO
        import json

        first = self.call(self.buyer, self.path, self.offer, 201)
        other = self.call(self.make_buyer(), self.path, self.offer, 201)
        quote = self.call(self.driver, "loads/", {"inquiry": other["id"], "fee": "90"}, 201)
        self.call(self.seller.user, f'inquiries/{first["id"]}/accept/', {"quote": quote["id"]}, 400)
        self.assertFalse(Delivery.objects.exists())
        out = StringIO()
        call_command("market_pilot", "--since", self.today, stdout=out)
        self.assertEqual(json.loads(out.getvalue())["listings_with_two_or_more_distinct_bidders"], 1)
        self.call(self.buyer, f'inquiries/{first["id"]}/cancel/', {})
        self.assertEqual(len(self.call(self.driver, "loads/")), 1)
