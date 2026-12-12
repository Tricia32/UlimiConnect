from datetime import timedelta
from unittest.mock import Mock, patch
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone
from requests import Timeout

from .models import MarketPrice, ZamaceQuote
from .zamace import HISTORY, SPOT, spot_cards, sync_zamace


def quote(days=0, **overrides):
    return {
        "id": str(uuid4()), "date": (timezone.localdate() - timedelta(days=days)).isoformat(),
        "currency": "zmw", "commodity": "maize", "location": "Kabwe",
        "price": 5000, "quantity": 20, "publicly_visible": True,
        "quality_grade": "A", "unit_measure": "Metric Tonnes", **overrides,
    }


def response(rows):
    result = Mock()
    result.json.return_value = rows
    return result


@patch("apps.market_prices.zamace.requests.get")
class ZamaceTests(TestCase):
    def test_repeat_sync_preserves_series_and_units(self, get):
        old, new = quote(9), quote(1, price=5100)
        rows = [old, new, quote(quality_grade="B"), quote(8, location="Monze")]
        get.side_effect = lambda url, **kw: response({SPOT: rows, HISTORY: [old, history]}[url])
        history = quote(20, location="Lusaka")
        sync_zamace()
        new["price"] = 5150
        self.assertEqual(sync_zamace(), {"spot": 4, "history": 1})
        self.assertEqual(ZamaceQuote.objects.count(), 5)
        cards = spot_cards()
        self.assertEqual(len(cards), 3)
        self.assertEqual(cards[1]["zmw_per_50kg"], "257.50")
        self.assertEqual(cards[1]["observed_on"], new["date"])
        self.assertTrue(cards[-1]["stale"])
        self.assertFalse(MarketPrice.objects.exists())

    def test_bad_feed_keeps_last_good_snapshot(self, get):
        get.side_effect = [response([quote()]), Timeout(), response([
            quote(currency="usd"), quote(unit_measure="bags"), quote(price=-1),
            quote(publicly_visible=False), quote(-1), {}, quote(price="NaN"),
        ]), Timeout()]
        sync_zamace()
        before = spot_cards()
        with self.assertRaises(ValueError):
            sync_zamace()
        with self.assertRaises(Timeout):
            sync_zamace()
        self.assertEqual(spot_cards(), before)

    def test_removed_spot_is_archived(self, get):
        get.side_effect = [response([quote()]), response([]),
                           response([quote(location="Monze")]), response([])]
        sync_zamace()
        sync_zamace()
        self.assertEqual(ZamaceQuote.objects.count(), 2)
        self.assertEqual([row["region"] for row in spot_cards()], ["Monze"])
