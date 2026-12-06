"""Celery tasks for FarmerScore recomputation."""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger("apps.analytics.tasks")


@shared_task(name="analytics.recompute_farmer_credit_score")
def recompute_farmer_credit_score(farmer_id: str, season: str | None = None) -> str:
    """Recompute a single farmer's credit score."""
    from apps.farmers.models import Farmer

    from .services import FarmerCreditScoringService

    farmer = Farmer.objects.get(pk=farmer_id)
    record = FarmerCreditScoringService.compute(
        farmer,
        season=season or FarmerCreditScoringService.current_season(),
        force=True,
    )
    return str(record.id)


@shared_task(name="analytics.nightly_recompute_all_scores")
def nightly_recompute_all_scores(season: str | None = None) -> dict:
    """Nightly batch recompute of all active farmer credit scores.

    Scheduled via django-celery-beat at 02:00 CAT daily.
    Iterates all active farmers in batches of 200,
    calls compute_score() and upserts FarmerCreditScore for current season.
    Logs total farmers processed and any errors — does NOT raise.
    """
    from apps.farmers.models import Farmer

    from .services import FarmerCreditScoringService

    resolved_season = season or FarmerCreditScoringService.current_season()
    processed = 0
    errors = 0

    farmer_qs = Farmer.objects.filter(is_deleted=False).only("id").iterator(chunk_size=200)

    for farmer in farmer_qs:
        try:
            FarmerCreditScoringService.compute(farmer, season=resolved_season, force=True)
            processed += 1
        except Exception:
            errors += 1
            logger.exception(
                "nightly_recompute_all_scores failed for farmer %s", farmer.id
            )

    logger.info(
        "nightly_recompute_all_scores complete: processed=%d, errors=%d, season=%s",
        processed, errors, resolved_season,
    )
    return {"processed": processed, "errors": errors, "season": resolved_season}