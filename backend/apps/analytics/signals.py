"""Signals that invalidate and recompute FarmerScore after source data changes."""
from __future__ import annotations

import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.farmers.models import Farmer
from apps.marketplace.models import ProduceListing, Rating
from apps.payments.models import PaymentRecord

from .services import FarmerCreditScoringService
from .tasks import recompute_farmer_credit_score

logger = logging.getLogger("apps.analytics.signals")


def _schedule_recompute(farmer_id):
    season = FarmerCreditScoringService.current_season()
    try:
        FarmerCreditScoringService.invalidate_cache(farmer_id, season)
    except Exception:
        logger.warning("Failed to invalidate FarmerScore cache for farmer %s", farmer_id, exc_info=True)

    def enqueue():
        try:
            recompute_farmer_credit_score.delay(str(farmer_id), season)
        except Exception:
            try:
                recompute_farmer_credit_score(str(farmer_id), season)
            except Exception:
                logger.exception("Fallback FarmerScore recompute failed for farmer %s", farmer_id)

    transaction.on_commit(enqueue)


@receiver(post_save, sender=Farmer)
def farmer_saved_recompute_score(sender, instance, **kwargs):
    _schedule_recompute(instance.id)


@receiver(post_save, sender=PaymentRecord)
@receiver(post_delete, sender=PaymentRecord)
def payment_changed_recompute_score(sender, instance, **kwargs):
    _schedule_recompute(instance.farmer_id)


@receiver(post_save, sender=ProduceListing)
@receiver(post_delete, sender=ProduceListing)
def listing_changed_recompute_score(sender, instance, **kwargs):
    _schedule_recompute(instance.farmer_id)


@receiver(post_save, sender=Rating)
@receiver(post_delete, sender=Rating)
def rating_changed_recompute_score(sender, instance, **kwargs):
    farmer_id = (
        Farmer.all_objects.filter(user_id=instance.ratee_id)
        .values_list("id", flat=True)
        .first()
    )
    if farmer_id:
        _schedule_recompute(farmer_id)
