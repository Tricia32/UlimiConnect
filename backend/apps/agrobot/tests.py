"""Tests for agrobot module."""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from apps.farmers.models import Farmer
from apps.market_prices.models import MarketPrice
from apps.marketplace.models import ProduceListing
from apps.marketplace.services import ListingService
from rest_framework.test import APIClient

from .services import ContextBuilderService, WebhookService

User = get_user_model()


class AgroBotTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

    def create_farmer(self):
        user = User.objects.create_user(
            email="ussd@example.com",
            phone_number="+260970000000",
            password="Test1234",
            full_name="Chanda Phiri",
            role="farmer",
        )
        return Farmer.objects.create(
            user=user,
            first_name="Chanda",
            last_name="Phiri",
            gender="M",
            nrc_number="123456/12/1",
            phone_number="0970000000",
            is_verified=True,
        )

    def create_listing(self, farmer):
        return ListingService.create_listing(
            farmer=farmer,
            produce_name="Maize",
            quantity="10",
            unit=ProduceListing.Unit.BAG_50KG,
            price_zmw="250.00",
            contact_consent=True,
        )

    def test_greeting_unknown_user(self):
        msg = ContextBuilderService.build_greeting("+260999999999")
        self.assertIn("Welcome", msg)

    def test_greeting_known_user_uses_full_name(self):
        User.objects.create_user(
            email="agrobot@example.com",
            phone_number="+260970000009",
            password="Test1234",
            full_name="Agnes Mwila",
            role="farmer",
        )
        msg = ContextBuilderService.build_greeting("+260970000009")
        self.assertIn("Agnes", msg)

    def test_ussd_menu(self):
        self.create_farmer()

        resp = WebhookService.handle_ussd("sess1", "+260970000000", "")
        self.assertTrue(resp.startswith("CON"))
        self.assertIn("Welcome to Ulimi Connect", resp)
        self.assertIn("1. My Payments", resp)
        self.assertIn("2. My Listings", resp)
        self.assertIn("3. Market Prices", resp)

    def test_ussd_exit(self):
        resp = WebhookService.handle_ussd("sess1", "+260970000000", "3")
        self.assertTrue(resp.startswith("END"))
        self.assertIn("not registered on Ulimi Connect", resp)

    def test_ussd_unknown_option_shows_menu_again(self):
        self.create_farmer()

        resp = WebhookService.handle_ussd("sess-unknown", "+260970000000", "4")
        self.assertTrue(resp.startswith("CON Invalid option."))
        self.assertIn("3. Market Prices", resp)

    def test_ussd_listings_menu_reports_farmer_listings(self):
        farmer = self.create_farmer()
        listing = self.create_listing(farmer)

        menu = WebhookService.handle_ussd("sess-listings", "+260970000000", "2")
        self.assertTrue(menu.startswith("CON"))
        self.assertIn("1. Open listings", menu)
        self.assertIn("2. Latest listing", menu)

        open_listings = WebhookService.handle_ussd("sess-listings", "+260970000000", "2*1")
        self.assertTrue(open_listings.startswith("END"))
        self.assertIn("Maize", open_listings)

        latest = WebhookService.handle_ussd("sess-listings", "+260970000000", "2*2")
        self.assertTrue(latest.startswith("END"))
        self.assertIn("Maize", latest)
        self.assertIn(f"Ref: {listing.reference_code}", latest)
        self.assertIn("Status: Active", latest)
        self.assertIn("Buyers interested: 0", latest)

    def test_ussd_latest_listing_without_listings(self):
        self.create_farmer()

        resp = WebhookService.handle_ussd("sess-no-listings", "+260970000000", "2*2")
        self.assertEqual(resp, "END You have not posted any listings yet.")

    def test_ussd_market_prices_menu_compares_reference_and_market_price(self):
        self.create_farmer()
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.REFERENCE,
            price_zmw=Decimal("350.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2025/26",
        )
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.ZNFU_MARKET,
            price_zmw=Decimal("420.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2025/26",
        )

        menu = WebhookService.handle_ussd("sess-prices", "+260970000000", "3")
        self.assertTrue(menu.startswith("CON"))
        self.assertIn("1. Maize", menu)

        prices = WebhookService.handle_ussd("sess-prices", "+260970000000", "3*1")
        self.assertEqual(prices, "END Maize: ZMW 350.00 (Reference)\nZMW 420.00 (Market)\n20.0% diff")

    def test_whatsapp_listings_command_reports_open_listings(self):
        farmer = self.create_farmer()
        self.create_listing(farmer)

        reply = WebhookService.handle_whatsapp({"from": "+260970000000", "text": {"body": "Listings"}})
        self.assertIn("Maize", reply)
        self.assertNotIn("Welcome", reply)

    def test_whatsapp_listings_command_for_unregistered_number(self):
        reply = WebhookService.handle_whatsapp({"from": "+260999999999", "text": {"body": "listings"}})
        self.assertEqual(reply, "Phone number not registered.")

    @patch("apps.agrobot.views.WhatsAppWebhookView._signature_is_valid", return_value=False)
    def test_whatsapp_webhook_rejects_invalid_signature(self, mock_valid):
        response = self.client.post("/api/v1/agrobot/whatsapp/webhook/", {}, format="json")
        self.assertEqual(response.status_code, 403)

    @patch("apps.agrobot.views.WhatsAppCloudAPIService.send_text_message", return_value={"messages": [{"id": "wamid.1"}]})
    @patch("apps.agrobot.views.WebhookService.handle_whatsapp", return_value="Hello from Ulimi Connect")
    @patch("apps.agrobot.views.WhatsAppWebhookView._signature_is_valid", return_value=True)
    def test_whatsapp_webhook_sends_outbound_reply(self, mock_valid, mock_handle, mock_send):
        response = self.client.post(
            "/api/v1/agrobot/whatsapp/webhook/",
            {
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "messages": [
                                        {
                                            "from": "+260970000100",
                                            "text": {"body": "price maize"},
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ]
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        mock_handle.assert_called_once()
        mock_send.assert_called_once_with(to_phone="+260970000100", body="Hello from Ulimi Connect")

    @patch("apps.agrobot.views.settings.USSD_CALLBACK_SECRET", "")
    def test_ussd_callback_accepts_when_secret_not_configured(self):
        response = self.client.post("/api/v1/agrobot/ussd/callback/", {}, format="multipart")
        self.assertEqual(response.status_code, 200)

    @patch("apps.agrobot.views.settings.USSD_CALLBACK_SECRET", "shared-secret")
    def test_ussd_callback_rejects_invalid_secret_when_configured(self):
        response = self.client.post("/api/v1/agrobot/ussd/callback/", {}, format="multipart")
        self.assertEqual(response.status_code, 403)
