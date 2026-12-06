"""FarmerCreditScoringService — 6-signal weighted credit scoring.

Computes a creditworthiness score (0–100) for every registered farmer
using data already stored in Ulimi Connect's PostgreSQL database.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module
from typing import Any
from uuid import UUID

from django.core.cache import cache
from django.db import transaction

from django.utils import timezone

from ..models import FarmerConsentKey, FarmerCreditScore

logger = logging.getLogger("apps.analytics.credit_scoring")

log_audit_event = import_module("utils.audit").log_audit_event
observability = import_module("utils.observability")

# ── Scoring weights ─────────────────────────────────────────────────

WEIGHTS: dict[str, float] = {
    "listing_consistency":  0.25,   # seasons with a listing / seasons registered
    "sale_completion":      0.20,   # listings sold / listings that have closed
    "buyer_rating":         0.20,   # average buyer rating / 5
    "payment_receipt_rate": 0.10,   # payments completed / payments initiated
    "farm_accuracy":        0.10,   # abs(1 - cultivated_ha / total_land_ha), capped 0–1
    "profile_completeness": 0.10,   # fields: photo_url, gps_location, nrc_number, is_verified, 0.25 each
    "seasons_active":       0.05,   # min(seasons_on_platform / 5, 1.0)
}

CACHE_TTL_SECONDS = 60 * 15


# ── Helpers ─────────────────────────────────────────────────────────

def _season_from_date(d: date) -> str:
    """Derive the agricultural season string from a calendar date.

    The Zambian agricultural season runs Oct → Sep.
    Oct 2025 → "2025/26", Mar 2026 → "2025/26".
    """
    if d.month >= 10:
        return f"{d.year}/{str(d.year + 1)[-2:]}"
    return f"{d.year - 1}/{str(d.year)[-2:]}"


def _seasons_since_registration(created_at_date: date, today: date | None = None) -> int:
    """Count how many full agricultural seasons have elapsed since registration."""
    today = today or timezone.localdate()
    if created_at_date >= today:
        return 1  # current season at minimum

    seasons: set[str] = set()
    cursor = created_at_date
    while cursor <= today:
        seasons.add(_season_from_date(cursor))
        # Advance by ~3 months to avoid iterating daily
        cursor += timedelta(days=91)
    seasons.add(_season_from_date(today))
    return max(len(seasons), 1)


class FarmerCreditScoringService:
    """Compute and expose FarmerScore values from live operational data.

    Uses a 6-signal weighted model where each signal returns a float
    between 0.0 and 1.0.  The final score is ``round(Σ(signal × weight) × 100, 1)``.

    Score bands:
        PLATINUM  85–100
        GOLD      70–84
        SILVER    50–69
        UNRATED   < 50
    """

    WEIGHTS = WEIGHTS
    CACHE_TTL_SECONDS = CACHE_TTL_SECONDS

    # ── Season helpers ──────────────────────────────────────────────

    @staticmethod
    def current_season(today: date | None = None) -> str:
        today = today or timezone.localdate()
        if today.month >= 10:
            return f"{today.year}/{today.year + 1}"
        return f"{today.year - 1}/{today.year}"

    # ── Cache helpers ───────────────────────────────────────────────

    @staticmethod
    def cache_key(farmer_id: UUID | str, season: str) -> str:
        return f"farmerscore:{farmer_id}:{season}"

    @staticmethod
    def invalidate_cache(farmer_id: UUID | str, season: str | None = None) -> None:
        if season:
            cache.delete(FarmerCreditScoringService.cache_key(farmer_id, season))
            return
        current = FarmerCreditScoringService.current_season()
        cache.delete(FarmerCreditScoringService.cache_key(farmer_id, current))

    @classmethod
    def get_cached_snapshot(cls, farmer_id: UUID | str, season: str) -> dict | None:
        return cache.get(cls.cache_key(farmer_id, season))

    @classmethod
    def set_cached_snapshot(cls, score: FarmerCreditScore) -> dict:
        snapshot = cls.to_snapshot(score)
        cache.set(cls.cache_key(score.farmer_id, score.season), snapshot, timeout=cls.CACHE_TTL_SECONDS)
        return snapshot

    @staticmethod
    def to_snapshot(score: FarmerCreditScore) -> dict:
        return {
            "id": str(score.id),
            "farmer_id": str(score.farmer_id),
            "season": score.season,
            "score": float(score.score),
            "band": score.band,
            "signals": score.signals or {},
            "computed_at": score.computed_at.isoformat() if score.computed_at else None,
        }

    # ── Band classification ─────────────────────────────────────────

    @staticmethod
    def _get_band(score: float) -> str:
        """Classify a numeric score into a credit band.

        PLATINUM  85–100
        GOLD      70–84
        SILVER    50–69
        UNRATED   < 50
        """
        if score >= 85:
            return FarmerCreditScore.Band.PLATINUM
        if score >= 70:
            return FarmerCreditScore.Band.GOLD
        if score >= 50:
            return FarmerCreditScore.Band.SILVER
        return FarmerCreditScore.Band.UNRATED

    @staticmethod
    def _zero_signals() -> dict[str, float]:
        return {name: 0.0 for name in WEIGHTS}

    @classmethod
    def _is_unverified_zero_score(cls, score: FarmerCreditScore | None) -> bool:
        if score is None:
            return False

        return (
            float(score.score) == 0.0
            and score.band == FarmerCreditScore.Band.UNRATED
            and all(float(value or 0.0) == 0.0 for value in (score.signals or {}).values())
        )

    # ── Signal gathering ────────────────────────────────────────────

    @classmethod
    def _gather_signals(cls, farmer_id: UUID) -> dict[str, float]:
        """Query operational data and compute each raw signal (0.0–1.0).

        Each signal is wrapped in its own try/except — if any signal fails
        the error is logged and 0.0 is returned for that signal.
        """
        from apps.farmers.models import Farmer
        from django.db.models import Avg

        from apps.marketplace.models import ProduceListing, Rating
        from apps.payments.models import PaymentRecord

        farmer = (
            Farmer.all_objects
            .select_related("cooperative")
            .get(pk=farmer_id)
        )

        if not farmer.is_verified:
            return cls._zero_signals()

        signals: dict[str, float] = {}

        listings = ProduceListing.objects.filter(farmer_id=farmer_id).exclude(
            status=ProduceListing.Status.REMOVED
        )
        listing_seasons = {
            _season_from_date(created.date())
            for created in listings.values_list("created_at", flat=True)
            if created
        }

        # 1. listing_consistency: seasons with a listing / seasons registered
        try:
            seasons_registered = _seasons_since_registration(
                farmer.created_at.date() if farmer.created_at else timezone.localdate()
            )
            signals["listing_consistency"] = (
                min(len(listing_seasons) / seasons_registered, 1.0)
                if seasons_registered > 0
                else 0.0
            )
        except Exception:
            logger.exception("listing_consistency signal failed for farmer %s", farmer_id)
            signals["listing_consistency"] = 0.0

        # 1b. sale_completion: listings sold / listings that have closed
        try:
            closed = listings.filter(
                status__in=[
                    ProduceListing.Status.SOLD,
                    ProduceListing.Status.WITHDRAWN,
                    ProduceListing.Status.EXPIRED,
                ]
            ).count()
            sold = listings.filter(status=ProduceListing.Status.SOLD).count()
            signals["sale_completion"] = min(sold / closed, 1.0) if closed else 0.0
        except Exception:
            logger.exception("sale_completion signal failed for farmer %s", farmer_id)
            signals["sale_completion"] = 0.0

        # 1c. buyer_rating: average visible rating received / 5
        try:
            average = (
                Rating.objects.filter(ratee_id=farmer.user_id, is_hidden=False).aggregate(
                    value=Avg("score")
                )["value"]
                if farmer.user_id
                else None
            )
            signals["buyer_rating"] = min(float(average) / 5.0, 1.0) if average else 0.0
        except Exception:
            logger.exception("buyer_rating signal failed for farmer %s", farmer_id)
            signals["buyer_rating"] = 0.0

        # 2. payment_receipt_rate — completed payments / total payments
        try:
            payments = PaymentRecord.objects.filter(farmer_id=farmer_id)
            total_payments = payments.count()
            if total_payments == 0:
                signals["payment_receipt_rate"] = 0.0
            else:
                completed = payments.filter(status="COMPLETED").count()
                signals["payment_receipt_rate"] = min(completed / total_payments, 1.0)
        except Exception:
            logger.exception("payment_receipt_rate signal failed for farmer %s", farmer_id)
            signals["payment_receipt_rate"] = 0.0

        # 3. farm_accuracy — abs(1 - cultivated_ha / total_land_ha), capped 0–1
        try:
            declared_ha = float(farmer.total_land_ha or farmer.total_land_hectares or 0)
            actual_ha = float(farmer.cultivated_ha or farmer.cultivated_hectares or 0)
            if declared_ha > 0:
                error = abs(1.0 - actual_ha / declared_ha)
                signals["farm_accuracy"] = 1.0 - min(error, 1.0)
            else:
                signals["farm_accuracy"] = 0.0
        except Exception:
            logger.exception("farm_accuracy signal failed for farmer %s", farmer_id)
            signals["farm_accuracy"] = 0.0

        # 5. profile_completeness — photo_url, gps_location, nrc_number, is_verified
        try:
            completeness = 0.0
            if farmer.photo_url:
                completeness += 0.25
            if farmer.gps_location is not None:
                completeness += 0.25
            if farmer.nrc_number:
                completeness += 0.25
            if farmer.is_verified:
                completeness += 0.25
            signals["profile_completeness"] = completeness
        except Exception:
            logger.exception("profile_completeness signal failed for farmer %s", farmer_id)
            signals["profile_completeness"] = 0.0

        # 6. seasons_active: min(distinct listing seasons / 5, 1.0)
        try:
            signals["seasons_active"] = min(len(listing_seasons) / 5.0, 1.0)
        except Exception:
            logger.exception("seasons_active signal failed for farmer %s", farmer_id)
            signals["seasons_active"] = 0.0

        return signals

    # ── Core scoring ────────────────────────────────────────────────

    @classmethod
    def compute_score(cls, farmer_id: UUID) -> dict[str, Any]:
        """Compute the creditworthiness score for a single farmer.

        Formula:
            signals = _gather_signals(farmer_id)          # each 0.0 – 1.0
            score   = round(Σ(signal × weight) × 100, 1)  # 0.0 – 100.0

        Returns a dict with:
            farmer_id   — str(UUID)
            score       — float (0.0 – 100.0)
            band        — 'PLATINUM' | 'GOLD' | 'SILVER' | 'UNRATED'
            signals     — {signal_name: float}  (raw 0–1 values for UI breakdown bars)
            computed_at — ISO 8601 string
        """
        signals = cls._gather_signals(farmer_id)
        raw_score = sum(
            signals.get(name, 0.0) * weight
            for name, weight in cls.WEIGHTS.items()
        )
        score = round(raw_score * 100, 1)
        band = cls._get_band(score)
        computed_at = timezone.now()

        return {
            "farmer_id": str(farmer_id),
            "score": score,
            "band": band,
            "signals": signals,
            "computed_at": computed_at.isoformat(),
        }

    # ── Bulk operations ─────────────────────────────────────────────

    @classmethod
    def bulk_compute_for_camp(cls, camp: str) -> list[dict]:
        """Compute scores for all active farmers in the given camp.

        Uses ``ActiveFarmerManager.by_camp()`` to fetch farmer IDs.
        """
        from apps.farmers.models import Farmer

        farmer_ids = list(
            Farmer.objects.by_camp(camp).values_list("id", flat=True)
        )
        results: list[dict] = []
        for fid in farmer_ids:
            try:
                results.append(cls.compute_score(fid))
            except Exception:
                logger.exception("bulk_compute_for_camp failed for farmer %s", fid)
        return results

    # ── Persistence wrappers (backwards-compat with views/tasks) ───

    @classmethod
    @transaction.atomic
    def compute(
        cls,
        farmer,
        season: str | None = None,
        *,
        force: bool = False,
        overrides: dict | None = None,
    ) -> FarmerCreditScore:
        """Compute score and persist as a FarmerCreditScore record.

        This is the persistence wrapper called by views and tasks.
        """
        season = season or cls.current_season()
        result = cls.compute_score(farmer.id)

        record, _ = FarmerCreditScore.objects.update_or_create(
            farmer=farmer,
            season=season,
            defaults={
                "score": Decimal(str(result["score"])),
                "band": result["band"],
                "signals": result["signals"],
            },
        )

        cls.set_cached_snapshot(record)
        log_audit_event(
            "farmerscore_computed",
            farmer_id=str(farmer.id),
            season=season,
            score=str(record.score),
            band=record.band,
        )
        observability.record_metric(
            "analytics.farmerscore.computed", 1,
            season=season, band=record.band,
        )
        return record

    @classmethod
    def get_latest_score(
        cls,
        farmer,
        season: str | None = None,
        *,
        compute_if_missing: bool = True,
    ) -> FarmerCreditScore | None:
        """Retrieve the latest persisted score, optionally computing if absent."""
        season = season or cls.current_season()

        snapshot = cls.get_cached_snapshot(farmer.id, season)
        if snapshot:
            score_id = snapshot.get("id")
            if score_id:
                hit = FarmerCreditScore.objects.filter(pk=score_id).first()
                if hit:
                    if not farmer.is_verified and not cls._is_unverified_zero_score(hit):
                        return cls.compute(farmer, season=season, force=True)
                    return hit

        score = FarmerCreditScore.objects.filter(farmer=farmer, season=season).first()
        if score:
            if not farmer.is_verified and not cls._is_unverified_zero_score(score):
                return cls.compute(farmer, season=season, force=True)
            cls.set_cached_snapshot(score)
            return score

        if not compute_if_missing:
            return None
        return cls.compute(farmer, season=season)

    # ── Dashboard helpers ───────────────────────────────────────────

    @classmethod
    def as_dashboard_payload(cls, farmer, season: str | None = None) -> dict:
        score = cls.get_latest_score(farmer, season=season, compute_if_missing=True)
        if score is None:
            return {
                "band": FarmerCreditScore.Band.UNRATED,
                "value": 0,
                "signals": {},
                "computedAt": None,
            }
        return {
            "band": score.band,
            "value": float(score.score),
            "signals": score.signals or {},
            "computedAt": score.computed_at.isoformat() if score.computed_at else None,
            "season": score.season,
        }

    # ── Consent key sharing ─────────────────────────────────────────

    @classmethod
    def issue_consent_key(
        cls,
        farmer,
        *,
        season: str | None = None,
        issued_by=None,
        expires_in_days: int = 30,
        purpose: str = "",
    ) -> FarmerConsentKey:
        season = season or cls.current_season()
        expires_at = timezone.now() + timedelta(days=max(expires_in_days, 1))
        consent = FarmerConsentKey.objects.create(
            farmer=farmer,
            season=season,
            issued_by=issued_by,
            expires_at=expires_at,
            purpose=purpose,
            metadata={"issued_from": "analytics_api"},
        )
        log_audit_event(
            "farmerscore_consent_key_issued",
            farmer_id=str(farmer.id),
            season=season,
            consent_key_id=str(consent.id),
            expires_at=consent.expires_at.isoformat(),
        )
        return consent

    @classmethod
    def resolve_public_score(cls, consent_key: str) -> tuple[FarmerConsentKey, FarmerCreditScore]:
        consent = FarmerConsentKey.objects.select_related(
            "farmer", "farmer__user"
        ).get(consent_key=consent_key)
        if not consent.is_valid:
            raise PermissionError("This FarmerScore sharing key is inactive or expired.")

        score = cls.get_latest_score(consent.farmer, season=consent.season, compute_if_missing=True)
        if score is None:
            raise LookupError("No FarmerScore is available for this consent key.")

        consent.last_accessed_at = timezone.now()
        consent.save(update_fields=["last_accessed_at", "updated_at"])
        return consent, score

    # ── Score note (for UI display) ─────────────────────────────────

    @staticmethod
    def _score_note(score: float, band: str) -> str:
        if band == FarmerCreditScore.Band.PLATINUM:
            return "Strong record of listings, completed sales and buyer ratings."
        if band == FarmerCreditScore.Band.GOLD:
            return "Healthy activity with room to complete more sales or earn more buyer ratings."
        if band == FarmerCreditScore.Band.SILVER:
            return "Moderate activity detected; more completed sales and buyer ratings can lift this score."
        if score == 0:
            return "No verified marketplace activity has been captured yet for FarmerScore computation."
        return "Early-stage record with limited verified activity or inconsistent recent performance."

    @classmethod
    def explanation_payload(cls, record: FarmerCreditScore) -> dict[str, Any]:
        """Structured narrative + signal breakdown for Explainable AI dashboards."""
        score_val = float(record.score or 0)
        signals = dict(record.signals or {})
        contribution: dict[str, Any] = {}
        for signal_name, weight in WEIGHTS.items():
            raw = signals.get(signal_name)
            contrib = None
            if raw is not None:
                try:
                    contrib = round(float(raw) * float(weight) * 100.0, 2)
                except (TypeError, ValueError):
                    contrib = None
            contribution[signal_name] = {
                "weight": weight,
                "signal_value": raw,
                "contribution_pct": contrib,
            }
        return {
            "credit_score_id": str(record.id),
            "farmer_id": str(record.farmer_id),
            "season": record.season,
            "score": score_val,
            "band": record.band,
            "signals": signals,
            "signal_weights": WEIGHTS,
            "contributions": contribution,
            "narrative": cls._score_note(score_val, record.band),
            "computed_at": record.computed_at.isoformat() if record.computed_at else None,
        }
