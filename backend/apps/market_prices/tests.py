"""Tests for market prices."""
from decimal import Decimal
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.farmers.services import FarmerService
from apps.market_prices.models import MarketPrice
from apps.market_prices.tasks import refresh_market_prices
from apps.market_prices.services import PriceAlertService, ZNFUScraperService

User = get_user_model()


class MarketPriceTestCase(TestCase):
    def test_create_price(self):
        p = MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.REFERENCE,
            price_zmw=Decimal("350.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            province="Lusaka",
            season="2025/26",
        )
        self.assertEqual(p.commodity, MarketPrice.Commodity.MAIZE)

    def test_default_active_flag(self):
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.ZNFU_MARKET,
            price_zmw=Decimal("365.00"),
            season="2025/26",
        )
        self.assertTrue(MarketPrice.objects.first().is_active)


class MarketPriceServiceTestCase(TestCase):
    SAMPLE_HTML = """
    <html>
      <body>
        <table>
          <tr><th>Commodity</th><th>Price</th></tr>
          <tr><td>Maize</td><td>K350.00</td></tr>
          <tr><td>Soya Beans</td><td>1200.00</td></tr>
        </table>
      </body>
    </html>
    """

    def test_fetch_latest_prices_parses_table_rows(self):
        with patch("apps.market_prices.services.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.text = self.SAMPLE_HTML
            mock_response.raise_for_status.return_value = None
            mock_get.return_value = mock_response

            records = ZNFUScraperService.fetch_latest_prices()

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["commodity"], MarketPrice.Commodity.MAIZE)
        self.assertEqual(records[0]["price_zmw"], Decimal("350.00"))

    @patch("apps.market_prices.services.requests.get")
    def test_fetch_latest_prices_returns_empty_on_request_failure(self, mock_get):
        mock_get.side_effect = requests.RequestException("boom")

        records = ZNFUScraperService.fetch_latest_prices()

        self.assertEqual(records, [])

    def test_price_comparison_uses_latest_sources(self):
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
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.COMESA_REGIONAL,
            price_zmw=Decimal("430.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2025/26",
        )

        comparison = PriceAlertService.get_price_comparison(MarketPrice.Commodity.MAIZE)

        self.assertEqual(comparison["reference_price"], Decimal("350.00"))
        self.assertEqual(comparison["znfu_open_market"], Decimal("420.00"))
        self.assertEqual(comparison["comesa_regional"], Decimal("430.00"))
        # Market is 20% above the reference price: worth holding produce for now.
        self.assertEqual(comparison["market_vs_reference_pct"], 20.0)
        self.assertEqual(comparison["recommendation"], "HOLD")

    def test_price_comparison_uses_historical_price_records(self):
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
            price_zmw=Decimal("360.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2025/26",
        )
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.PLATFORM_HISTORICAL,
            price_zmw=Decimal("300.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2024/25",
        )
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.PLATFORM_HISTORICAL,
            price_zmw=Decimal("330.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2023/24",
        )

        comparison = PriceAlertService.get_price_comparison(MarketPrice.Commodity.MAIZE)

        self.assertEqual(comparison["platform_historical"], Decimal("315.00"))
        # Market is within 5% of the reference price, so there is little to gain by waiting.
        self.assertEqual(comparison["recommendation"], "SELL_NOW")

    def test_check_and_send_alerts_deduplicates_recent_alerts(self):
        user = User.objects.create_user(
            email="ceo-prices@ulimiconnect.local",
            full_name="Price Officer",
            phone_number="+260971100001",
            role="camp_extension_officer",
            password="Str0ng!Pass123",
        )
        FarmerService.register_farmer(
            {
                "first_name": "Mary",
                "last_name": "Banda",
                "gender": "F",
                "nrc_number": "123456/12/1",
                "phone_number": "+260971100002",
                "province": "Lusaka",
                "district": "Lusaka",
                "camp_extension": "Lusaka East",
                "primary_crop": "Maize",
                "gps_lat": "-15.416700",
                "gps_lng": "28.283300",
            },
            registered_by=user,
        )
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
            price_zmw=Decimal("450.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2025/26",
        )

        first_count = PriceAlertService.check_and_send_alerts(MarketPrice.Commodity.MAIZE)
        second_count = PriceAlertService.check_and_send_alerts(MarketPrice.Commodity.MAIZE)

        self.assertEqual(first_count, 1)
        self.assertEqual(second_count, 0)

    @patch("apps.market_prices.tasks.PriceAlertService.check_and_send_alerts", return_value=0)
    @patch("apps.market_prices.tasks.ZNFUScraperService.fetch_latest_prices")
    def test_refresh_market_prices_updates_historical_reference_price(self, mock_fetch_latest_prices, mock_alerts):
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.ZNFU_MARKET,
            price_zmw=Decimal("300.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2024/25",
            is_active=False,
        )
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.ZNFU_MARKET,
            price_zmw=Decimal("330.00"),
            unit=MarketPrice.Unit.BAG_50KG,
            season="2025/26",
            is_active=True,
        )
        mock_fetch_latest_prices.return_value = [
            {
                "commodity": MarketPrice.Commodity.MAIZE,
                "price_zmw": Decimal("420.00"),
                "unit": MarketPrice.Unit.BAG_50KG,
            }
        ]

        refresh_market_prices()

        historical = MarketPrice.objects.filter(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.PLATFORM_HISTORICAL,
            is_active=True,
        ).latest("recorded_at")
        self.assertEqual(historical.price_zmw, Decimal("315.00"))
        mock_alerts.assert_called()

    @patch("apps.market_prices.services.requests.get")
    def test_fetch_latest_prices_fetches_remote_html(self, mock_get):
        mock_response = Mock()
        mock_response.text = self.SAMPLE_HTML
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        records = ZNFUScraperService.fetch_latest_prices()

        self.assertEqual(len(records), 2)
        mock_get.assert_called_once()
