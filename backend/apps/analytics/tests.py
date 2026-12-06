from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics.models import FarmerConsentKey, FarmerCreditScore, YieldPrediction
from apps.analytics.services import FarmerCreditScoringService, HarvestIQService
from apps.analytics.services.farmer_activity import build_farmer_activity_timeline
from apps.farmers.models import Farmer
from apps.marketplace.models import ListingInquiry, ProduceListing, Rating
from apps.payments.models import PaymentRecord

User = get_user_model()


def at_noon(year, month, day):
    """Noon UTC on a given day: far enough from midnight that UTC and local dates agree."""
    return datetime(year, month, day, 12, 0, tzinfo=dt_timezone.utc)


class AnalyticsBaseTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="analytics@example.com",
            phone_number="+260978000001",
            password="Test1234",
            full_name="Score Tester",
            role="farmer",
        )
        self.farmer = Farmer.objects.create(
            user=self.user,
            first_name="Score",
            last_name="Tester",
            nrc_number="888888/88/1",
            gender="M",
            province="Eastern",
            district="Chipata",
            phone_number="+260978000001",
            total_land_hectares=10,
            cultivated_hectares=7,
            cooperative_name="Chipata Cooperative",
            cooperative_registration_number="COOP-001",
            is_verified=True,
            camp_extension="Msekera",
        )
        self._buyer_count = 0

    def create_payment(self, *, status="COMPLETED", amount="1200.00", quarter="2026-Q1"):
        return PaymentRecord.objects.create(
            idempotency_key=f"pay-{PaymentRecord.objects.count()+1}",
            farmer=self.farmer,
            amount=Decimal(amount),
            provider=PaymentRecord.Provider.LIPILA,
            status=status,
            quarter=quarter,
        )

    def create_listing(
        self,
        *,
        status=ProduceListing.Status.ACTIVE,
        quantity="90",
        unit=ProduceListing.Unit.BAG_50KG,
        created_at=None,
    ):
        listing = ProduceListing.objects.create(
            farmer=self.farmer,
            produce_name="Maize",
            quantity=Decimal(quantity),
            unit=unit,
            price_zmw=Decimal("350.00"),
            status=status,
            contact_consent_at=timezone.now(),
        )
        if created_at is not None:
            # created_at is auto_now_add, so a past season has to be written with an UPDATE.
            ProduceListing.objects.filter(pk=listing.pk).update(created_at=created_at)
            listing.refresh_from_db()
        return listing

    def create_buyer(self):
        self._buyer_count += 1
        return User.objects.create_user(
            email=f"analytics-buyer-{self._buyer_count}@example.com",
            phone_number=f"+2609785000{self._buyer_count:02d}",
            full_name=f"Buyer {self._buyer_count}",
            role="buyer",
        )

    def create_rating(self, listing, *, score=5, is_hidden=False):
        """A new buyer closes a deal on the listing and rates the farmer."""
        buyer = self.create_buyer()
        inquiry = ListingInquiry.objects.create(
            listing=listing,
            buyer=buyer,
            status=ListingInquiry.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        return Rating.objects.create(
            inquiry=inquiry,
            rater=buyer,
            ratee=listing.farmer.user,
            score=score,
            is_hidden=is_hidden,
        )

    def set_registered_at(self, when):
        """Backdate the farmer's registration (created_at is auto_now_add)."""
        Farmer.all_objects.filter(pk=self.farmer.pk).update(created_at=when)
        self.farmer.refresh_from_db()


class TestCreditScoringService(AnalyticsBaseTestCase):
    @patch("apps.analytics.services.credit_scoring.log_audit_event")
    def test_compute_emits_audit_log(self, mock_audit):
        self.create_payment(status="COMPLETED")
        listing = self.create_listing(status=ProduceListing.Status.SOLD)
        self.create_rating(listing, score=5)
        FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        mock_audit.assert_called()

    def test_returns_farmer_credit_score_instance(self):
        self.create_payment(status="COMPLETED")
        score = FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        self.assertIsInstance(score, FarmerCreditScore)

    def test_platinum_band_above_85(self):
        """Score ≥ 85 → PLATINUM."""
        # Strong signals across the board: a listing in every season on the platform,
        # every listing sold, five-star buyer ratings, completed payments, fuller profile.
        self.farmer.photo_url = "https://r2.example.com/photo.jpg"
        self.farmer.save()
        self.set_registered_at(at_noon(2026, 1, 5))
        for _ in range(3):
            self.create_payment(status="COMPLETED")
            listing = self.create_listing(
                status=ProduceListing.Status.SOLD, created_at=at_noon(2026, 2, 10)
            )
            self.create_rating(listing, score=5)

        with patch("django.utils.timezone.localdate", return_value=date(2026, 3, 15)):
            score = FarmerCreditScoringService.compute(self.farmer, "2025/2026")

        # 25 (listing every season) + 20 (all sold) + 20 (5-star ratings) + 10 (payments)
        # + 7 (7 of 10 ha cultivated) + 7.5 (3 of 4 profile fields) + 1 (1 season of 5)
        self.assertAlmostEqual(float(score.score), 90.5, places=1)
        self.assertEqual(score.band, "PLATINUM")

    def test_weights_sum_to_1(self):
        total = sum(FarmerCreditScoringService.WEIGHTS.values())
        self.assertAlmostEqual(float(total), 1.0)

    def test_new_farmer_gets_low_score(self):
        new_user = User.objects.create_user(
            email="new-farmer@example.com",
            phone_number="+260978000002",
            password="Test1234",
            full_name="New Farmer",
            role="farmer",
        )
        new_farmer = Farmer.objects.create(
            user=new_user,
            first_name="New",
            last_name="Farmer",
            nrc_number="888888/88/2",
            gender="F",
            province="Eastern",
            district="Chipata",
            phone_number="+260978000002",
            total_land_hectares=0,
            cultivated_hectares=0,
        )
        score = FarmerCreditScoringService.compute(new_farmer, "2025/2026")
        self.assertEqual(score.band, "UNRATED")

    def test_score_upserted_not_duplicated(self):
        FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        self.assertEqual(FarmerCreditScore.objects.filter(farmer=self.farmer, season="2025/2026").count(), 1)

    def test_cache_snapshot_created_after_compute(self):
        score = FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        snapshot = FarmerCreditScoringService.get_cached_snapshot(self.farmer.id, "2025/2026")
        self.assertEqual(snapshot["id"], str(score.id))

    def test_invalidate_cache_clears_snapshot(self):
        FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        FarmerCreditScoringService.invalidate_cache(self.farmer.id, "2025/2026")
        snapshot = FarmerCreditScoringService.get_cached_snapshot(self.farmer.id, "2025/2026")
        self.assertIsNone(snapshot)

    def test_compute_score_returns_required_keys(self):
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        self.assertIn("farmer_id", result)
        self.assertIn("score", result)
        self.assertIn("band", result)
        self.assertIn("signals", result)
        self.assertIn("computed_at", result)

    def test_signals_all_between_0_and_1(self):
        self.create_payment(status="COMPLETED")
        listing = self.create_listing(status=ProduceListing.Status.SOLD)
        self.create_rating(listing, score=5)
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        for signal_name, value in result["signals"].items():
            self.assertGreaterEqual(value, 0.0, f"{signal_name} below 0")
            self.assertLessEqual(value, 1.0, f"{signal_name} above 1")

    def test_score_between_0_and_100(self):
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        self.assertGreaterEqual(result["score"], 0.0)
        self.assertLessEqual(result["score"], 100.0)

    def test_band_classification(self):
        self.assertEqual(FarmerCreditScoringService._get_band(90.0), "PLATINUM")
        self.assertEqual(FarmerCreditScoringService._get_band(85.0), "PLATINUM")
        self.assertEqual(FarmerCreditScoringService._get_band(84.9), "GOLD")
        self.assertEqual(FarmerCreditScoringService._get_band(70.0), "GOLD")
        self.assertEqual(FarmerCreditScoringService._get_band(69.9), "SILVER")
        self.assertEqual(FarmerCreditScoringService._get_band(50.0), "SILVER")
        self.assertEqual(FarmerCreditScoringService._get_band(49.9), "UNRATED")
        self.assertEqual(FarmerCreditScoringService._get_band(0.0), "UNRATED")

    def test_payment_receipt_rate_signal(self):
        self.create_payment(status="COMPLETED")
        self.create_payment(status="COMPLETED")
        self.create_payment(status="FAILED")
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        # 2 COMPLETED out of 3 = 0.667
        self.assertAlmostEqual(result["signals"]["payment_receipt_rate"], 2 / 3, places=2)

    def test_sale_completion_signal(self):
        self.create_listing(status=ProduceListing.Status.ACTIVE)
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        # Nothing has closed yet, so there is no sales record to score.
        self.assertEqual(result["signals"]["sale_completion"], 0.0)

        for _ in range(3):
            self.create_listing(status=ProduceListing.Status.SOLD)
        self.create_listing(status=ProduceListing.Status.WITHDRAWN)
        self.create_listing(status=ProduceListing.Status.EXPIRED)
        self.create_listing(status=ProduceListing.Status.REMOVED)
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        # 3 SOLD out of 5 closed (sold, withdrawn, expired); open and removed listings are ignored
        self.assertAlmostEqual(result["signals"]["sale_completion"], 0.6, places=2)

    def test_buyer_rating_signal(self):
        listing = self.create_listing(status=ProduceListing.Status.SOLD)
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        self.assertEqual(result["signals"]["buyer_rating"], 0.0)

        self.create_rating(listing, score=5)
        returned = self.create_rating(listing, score=3)
        self.create_rating(listing, score=1, is_hidden=True)
        # The farmer's own rating of a buyer is not a rating of the farmer.
        Rating.objects.create(inquiry=returned.inquiry, rater=self.user, ratee=returned.rater, score=1)
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        # Visible ratings received: (5 + 3) / 2 = 4 stars out of 5; the hidden 1-star is excluded
        self.assertAlmostEqual(result["signals"]["buyer_rating"], 0.8, places=2)

    def test_listing_seasons_drive_consistency_and_seasons_active(self):
        # Registered in the 2023/24 season and scored in 2025/26: three seasons on the platform.
        self.set_registered_at(at_noon(2023, 11, 15))
        self.create_listing(created_at=at_noon(2023, 12, 1))  # 2023/24
        self.create_listing(created_at=at_noon(2024, 3, 20))  # 2023/24 again
        self.create_listing(created_at=at_noon(2026, 1, 10))  # 2025/26
        # Taken down by a moderator in 2024/25: does not count as a season with a listing.
        self.create_listing(status=ProduceListing.Status.REMOVED, created_at=at_noon(2024, 11, 5))

        with patch("django.utils.timezone.localdate", return_value=date(2026, 3, 15)):
            result = FarmerCreditScoringService.compute_score(self.farmer.id)

        # Listings in 2 of the 3 seasons since registration
        self.assertAlmostEqual(result["signals"]["listing_consistency"], 2 / 3, places=2)
        # 2 distinct listing seasons out of the 5 that earn full marks
        self.assertAlmostEqual(result["signals"]["seasons_active"], 0.4, places=2)

    def test_profile_completeness_signal(self):
        # farmer has nrc_number and is_verified → 0.50
        self.farmer.photo_url = ""
        self.farmer.gps_location = None
        self.farmer.save()
        result = FarmerCreditScoringService.compute_score(self.farmer.id)
        self.assertAlmostEqual(result["signals"]["profile_completeness"], 0.50, places=2)

    def test_unverified_farmer_score_stays_zero(self):
        self.farmer.is_verified = False
        self.farmer.save(update_fields=["is_verified"])

        result = FarmerCreditScoringService.compute_score(self.farmer.id)

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["band"], "UNRATED")
        self.assertTrue(all(value == 0.0 for value in result["signals"].values()))

    def test_get_latest_score_recomputes_stale_positive_score_for_unverified_farmer(self):
        stale = FarmerCreditScore.objects.create(
            farmer=self.farmer,
            season="2025/2026",
            score=Decimal("21.0"),
            band=FarmerCreditScore.Band.UNRATED,
            signals={"profile_completeness": 0.25, "farm_accuracy": 0.45},
        )
        FarmerCreditScoringService.set_cached_snapshot(stale)
        self.farmer.is_verified = False
        self.farmer.save(update_fields=["is_verified"])

        refreshed = FarmerCreditScoringService.get_latest_score(self.farmer, season="2025/2026")

        self.assertEqual(float(refreshed.score), 0.0)
        self.assertEqual(refreshed.band, FarmerCreditScore.Band.UNRATED)
        self.assertTrue(all(float(value or 0.0) == 0.0 for value in refreshed.signals.values()))

    def test_issue_consent_key_creates_active_share(self):
        consent = FarmerCreditScoringService.issue_consent_key(self.farmer, season="2025/2026", issued_by=self.user, purpose="Bank review")
        self.assertTrue(consent.is_active)
        self.assertEqual(consent.purpose, "Bank review")

    def test_resolve_public_score_marks_last_access(self):
        FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        consent = FarmerCreditScoringService.issue_consent_key(self.farmer, season="2025/2026", issued_by=self.user)
        resolved_consent, score = FarmerCreditScoringService.resolve_public_score(consent.consent_key)
        self.assertEqual(score.season, "2025/2026")
        self.assertIsNotNone(resolved_consent.last_accessed_at)

    def test_expired_consent_key_is_rejected(self):
        consent = FarmerConsentKey.objects.create(
            farmer=self.farmer,
            season="2025/2026",
            issued_by=self.user,
            expires_at=timezone.now() - timedelta(days=1),
        )
        with self.assertRaises(PermissionError):
            FarmerCreditScoringService.resolve_public_score(consent.consent_key)

    def test_bulk_compute_for_camp(self):
        results = FarmerCreditScoringService.bulk_compute_for_camp("Msekera")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["farmer_id"], str(self.farmer.id))

    def test_signals_stored_in_model(self):
        self.create_payment(status="COMPLETED")
        score = FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        self.assertIsInstance(score.signals, dict)
        self.assertEqual(
            set(score.signals),
            {
                "listing_consistency",
                "sale_completion",
                "buyer_rating",
                "payment_receipt_rate",
                "farm_accuracy",
                "profile_completeness",
                "seasons_active",
            },
        )

    @override_settings(CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "analytics-tests",
        }
    })
    def test_get_latest_score_uses_cache_without_recompute(self):
        score = FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        FarmerCreditScoringService.set_cached_snapshot(score)
        with patch.object(FarmerCreditScoringService, "compute", wraps=FarmerCreditScoringService.compute) as mock_compute:
            cached = FarmerCreditScoringService.get_latest_score(self.farmer, season="2025/2026")
        self.assertEqual(cached.id, score.id)
        mock_compute.assert_not_called()


class TestScoreRecomputeSignals(AnalyticsBaseTestCase):
    """Marketplace activity schedules a FarmerScore recompute once the change commits."""

    def current_score(self):
        return FarmerCreditScore.objects.get(
            farmer=self.farmer, season=FarmerCreditScoringService.current_season()
        )

    def test_listing_change_recomputes_farmer_score(self):
        with self.captureOnCommitCallbacks(execute=True):
            listing = self.create_listing()
        self.assertEqual(self.current_score().signals["sale_completion"], 0.0)

        with self.captureOnCommitCallbacks(execute=True):
            listing.status = ProduceListing.Status.SOLD
            listing.save(update_fields=["status", "updated_at"])
        self.assertEqual(self.current_score().signals["sale_completion"], 1.0)

    def test_rating_change_recomputes_rated_farmer_score(self):
        listing = self.create_listing(status=ProduceListing.Status.SOLD)

        with self.captureOnCommitCallbacks(execute=True):
            rating = self.create_rating(listing, score=4)
        self.assertAlmostEqual(self.current_score().signals["buyer_rating"], 0.8, places=2)

        with self.captureOnCommitCallbacks(execute=True):
            rating.delete()
        self.assertEqual(self.current_score().signals["buyer_rating"], 0.0)


class TestFarmerActivityTimeline(AnalyticsBaseTestCase):
    def test_timeline_reports_listings_alongside_payments(self):
        listing = self.create_listing(status=ProduceListing.Status.SOLD)
        payment = self.create_payment(status="COMPLETED")

        events = build_farmer_activity_timeline(self.farmer.id)

        by_type = {event["type"]: event for event in events}
        self.assertEqual(set(by_type), {"farmer_registered", "payment", "listing"})
        self.assertEqual(by_type["listing"]["ref_id"], str(listing.id))
        self.assertEqual(by_type["listing"]["status"], ProduceListing.Status.SOLD)
        self.assertIn(listing.reference_code, by_type["listing"]["summary"])
        self.assertEqual(by_type["payment"]["ref_id"], str(payment.id))
        timestamps = [event["timestamp"] for event in events]
        self.assertEqual(timestamps, sorted(timestamps, reverse=True))


class TestHarvestIQService(AnalyticsBaseTestCase):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        HarvestIQService._model = None
        self.farmer.primary_crop = "Maize"
        self.farmer.save(update_fields=["primary_crop"])

    @patch("apps.analytics.services.yield_prediction.log_audit_event")
    def test_predict_emits_audit_log(self, mock_audit):
        fake_model = Mock()
        fake_model.predict.return_value = [2450.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            HarvestIQService.predict(self.farmer.id, "2025/26")
        mock_audit.assert_called()

    def test_returns_required_keys(self):
        fake_model = Mock()
        fake_model.predict.return_value = [2450.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            result = HarvestIQService.predict(self.farmer.id, "2025/26")
        self.assertIn("farmer_id", result)
        self.assertIn("season", result)
        self.assertIn("predicted_kg_per_hectare", result)
        self.assertIn("predicted_total_kg", result)
        self.assertIn("confidence_band", result)
        self.assertIn("risk_flags", result)

    def test_prediction_is_persisted(self):
        fake_model = Mock()
        fake_model.predict.return_value = [2500.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            HarvestIQService.predict(self.farmer.id, "2025/26")
        self.assertTrue(YieldPrediction.objects.filter(farmer=self.farmer, season="2025/26").exists())

    def test_prediction_recompute_refreshes_computed_at(self):
        fake_model = Mock()
        fake_model.predict.return_value = [2500.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            HarvestIQService.predict(self.farmer.id, "2025/26")
        prediction = YieldPrediction.objects.get(farmer=self.farmer, season="2025/26")
        first_computed_at = prediction.computed_at

        HarvestIQService.CACHE_TTL_SECONDS = 0
        from django.core.cache import cache
        cache.delete(HarvestIQService._cache_key(self.farmer.id, "2025/26"))

        fake_model.predict.return_value = [2600.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            HarvestIQService.predict(self.farmer.id, "2025/26")
        prediction.refresh_from_db()

        self.assertGreater(prediction.computed_at, first_computed_at)
        self.assertEqual(float(prediction.predicted_kg_per_hectare), 2600.0)

    def test_prediction_passes_input_support_feature_as_zero(self):
        fake_model = Mock()
        fake_model.predict.return_value = [2500.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            HarvestIQService.predict(self.farmer.id, "2025/26")
        prediction = YieldPrediction.objects.get(farmer=self.farmer, season="2025/26")
        self.assertEqual(prediction.input_snapshot["input_support"], 0)

        # The model is trained on exactly these feature columns.
        features = fake_model.predict.call_args.args[0]
        self.assertEqual(
            set(features.columns),
            {
                "province",
                "district",
                "crop_type",
                "farm_size_ha",
                "planting_month",
                "seasonal_rainfall_mm",
                "historical_avg_yield_kg",
                "ndvi_score",
                "input_support",
            },
        )
        self.assertEqual(int(features.iloc[0]["input_support"]), 0)

    def test_sold_listings_across_three_seasons_raise_confidence_band(self):
        for sold_in in (at_noon(2023, 11, 20), at_noon(2024, 11, 20), at_noon(2025, 11, 20)):
            self.create_listing(status=ProduceListing.Status.SOLD, created_at=sold_in)

        fake_model = Mock()
        fake_model.predict.return_value = [3100.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            result = HarvestIQService.predict(self.farmer.id, "2025/26")
        self.assertEqual(result["confidence_band"], "HIGH")

    def test_historical_average_counts_only_sold_listings_with_a_weight_unit(self):
        season_day = at_noon(2025, 11, 20)
        sold = ProduceListing.Status.SOLD
        self.create_listing(status=sold, quantity="90", unit=ProduceListing.Unit.BAG_50KG, created_at=season_day)
        self.create_listing(status=sold, quantity="2", unit=ProduceListing.Unit.TONNE, created_at=season_day)
        # Crates are not a weight, and unsold produce is not a harvest record.
        self.create_listing(status=sold, quantity="40", unit=ProduceListing.Unit.CRATE, created_at=season_day)
        self.create_listing(
            status=ProduceListing.Status.ACTIVE, quantity="500", unit=ProduceListing.Unit.KG, created_at=season_day
        )
        self.create_listing(
            status=ProduceListing.Status.WITHDRAWN, quantity="500", unit=ProduceListing.Unit.KG, created_at=season_day
        )

        fake_model = Mock()
        fake_model.predict.return_value = [2500.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            result = HarvestIQService.predict(self.farmer.id, "2025/26")

        prediction = YieldPrediction.objects.get(farmer=self.farmer, season="2025/26")
        # 4,500 kg + 2,000 kg sold in one season across the farmer's 10 ha
        self.assertAlmostEqual(prediction.input_snapshot["historical_avg_yield_kg"], 650.0)
        self.assertEqual(result["confidence_band"], "MEDIUM")

    def test_prediction_without_sales_history_uses_crop_baseline(self):
        self.create_listing(status=ProduceListing.Status.ACTIVE)

        fake_model = Mock()
        fake_model.predict.return_value = [2500.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            result = HarvestIQService.predict(self.farmer.id, "2025/26")

        prediction = YieldPrediction.objects.get(farmer=self.farmer, season="2025/26")
        self.assertEqual(prediction.input_snapshot["historical_avg_yield_kg"], 2200.0)
        self.assertEqual(result["confidence_band"], "LOW")

    def test_predict_for_district_aggregates_results(self):
        fake_model = Mock()
        fake_model.predict.return_value = [2200.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            result = HarvestIQService.predict_for_district("Chipata", "2025/26")
        self.assertEqual(result["district"], "Chipata")
        self.assertIn("total_predicted_mt", result)
        self.assertIn("recommended_depot_capacity_mt", result)

    def test_predict_for_district_matches_legacy_district_ref(self):
        from apps.farmers.models import District, Province

        province = Province.objects.create(name="Eastern Ref")
        district = District.objects.create(name="Legacy Chipata", province=province)
        self.farmer.district_ref = district
        self.farmer.district_text = ""
        self.farmer.save(update_fields=["district_ref", "district_text", "updated_at"])

        fake_model = Mock()
        fake_model.predict.return_value = [2200.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            result = HarvestIQService.predict_for_district("Legacy Chipata", "2025/2026")

        self.assertEqual(result["district"], "Legacy Chipata")
        self.assertEqual(result["season"], "2025/26")


class TestAnalyticsAPI(AnalyticsBaseTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.other_user = User.objects.create_user(
            email="other@example.com",
            phone_number="+260978000099",
            password="Test1234",
            full_name="Other Farmer",
            role="farmer",
        )
        self.other_farmer = Farmer.objects.create(
            user=self.other_user,
            first_name="Other",
            last_name="Farmer",
            nrc_number="999999/88/1",
            gender="M",
            province="Eastern",
            district="Chipata",
            phone_number="+260978000099",
            total_land_hectares=4,
            cultivated_hectares=2,
        )
        self.own_score = FarmerCreditScoringService.compute(self.farmer, "2025/2026")
        self.other_score = FarmerCreditScoringService.compute(self.other_farmer, "2025/2026")

    def test_farmer_only_sees_own_credit_scores(self):
        self.client.force_authenticate(self.user)
        response = self.client.get("/api/v1/analytics/credit-scores/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["id"], str(self.own_score.id))

    def test_farmer_cannot_compute_other_farmer_score(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/analytics/credit-scores/compute/",
            {"farmer_id": str(self.other_farmer.id), "season": "2026/2027"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["error"]["code"], "PERMISSION_DENIED")

    def test_farmer_cannot_access_other_credit_score_detail(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(f"/api/v1/analytics/credit-scores/{self.other_score.id}/")
        self.assertEqual(response.status_code, 404)

    def test_credit_score_list_uses_computed_at_pagination_without_error(self):
        self.client.force_authenticate(self.user)
        response = self.client.get("/api/v1/analytics/credit-scores/")
        self.assertEqual(response.status_code, 200)

    def test_buyer_cannot_list_credit_scores(self):
        buyer = User.objects.create_user(
            email="buyer@example.com",
            phone_number="+260978000066",
            password="Test1234",
            full_name="Produce Buyer",
            role="buyer",
        )
        self.client.force_authenticate(buyer)
        response = self.client.get("/api/v1/analytics/credit-scores/")
        self.assertEqual(response.status_code, 403)

    def test_latest_endpoint_returns_own_score(self):
        # Without a season the endpoint serves the current one, whichever that is today.
        current_score = FarmerCreditScoringService.compute(
            self.farmer, FarmerCreditScoringService.current_season()
        )
        self.client.force_authenticate(self.user)
        response = self.client.get("/api/v1/analytics/credit-scores/latest/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(current_score.id))

        response = self.client.get("/api/v1/analytics/credit-scores/latest/", {"season": "2025/2026"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(self.own_score.id))

    def test_staff_can_compute_farmer_score(self):
        moderator = User.objects.create_user(
            email="moderator@example.com",
            phone_number="+260978000010",
            password="Test1234",
            full_name="Score Moderator",
            role="moderator",
        )
        self.client.force_authenticate(moderator)
        response = self.client.post(
            "/api/v1/analytics/credit-scores/compute/",
            {"farmer_id": str(self.farmer.id), "season": "2026/2027"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["season"], "2026/2027")

    def test_farmer_can_issue_own_consent_key(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/analytics/credit-scores/consent-keys/",
            {"season": "2025/2026", "purpose": "Buyer verification"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertIn("consent_key", response.data)

    def test_public_consent_endpoint_returns_reduced_score_payload(self):
        consent = FarmerCreditScoringService.issue_consent_key(self.farmer, season="2025/2026", issued_by=self.user)
        response = self.client.get(f"/api/v1/analytics/public/score/{consent.consent_key}/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("consent", response.data)
        self.assertIn("score", response.data)

    def test_public_consent_endpoint_rejects_expired_key(self):
        consent = FarmerConsentKey.objects.create(
            farmer=self.farmer,
            season="2025/2026",
            issued_by=self.user,
            expires_at=timezone.now() - timedelta(days=1),
        )
        response = self.client.get(f"/api/v1/analytics/public/score/{consent.consent_key}/")
        self.assertEqual(response.status_code, 403)

    def test_compute_response_contains_signals(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/analytics/credit-scores/compute/",
            {"season": "2026/2027"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("signals", response.data)
        self.assertIsInstance(response.data["signals"], dict)

    def test_moderator_can_request_yield_prediction(self):
        moderator = User.objects.create_user(
            email="yield-moderator@example.com",
            phone_number="+260978000077",
            password="Test1234",
            full_name="Yield Moderator",
            role="moderator",
        )
        self.client.force_authenticate(moderator)
        fake_model = Mock()
        fake_model.predict.return_value = [2300.0]
        with patch.object(HarvestIQService, "_get_model", return_value=fake_model):
            response = self.client.post(
                "/api/v1/analytics/yield-prediction/",
                {"farmer_id": str(self.farmer.id), "season": "2025/26"},
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["farmer_id"], str(self.farmer.id))

    def test_farmer_cannot_request_yield_prediction(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/analytics/yield-prediction/",
            {"farmer_id": str(self.farmer.id), "season": "2025/26"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
