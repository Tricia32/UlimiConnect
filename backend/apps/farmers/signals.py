"""Cache invalidation signals for location models."""
import logging

from django.core.cache import cache
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .models import Camp, District, Province

logger = logging.getLogger(__name__)


@receiver([post_save, post_delete], sender=Province)
def invalidate_province_cache(sender, **kwargs):
    """Clear the provinces cache when a Province is created/updated/deleted."""
    cache.delete("locations:provinces")
    cache.delete("locations:registration-hierarchy")
    logger.debug("Invalidated locations:provinces cache")


@receiver(pre_save, sender=District)
def remember_previous_district_scope(sender, instance, **kwargs):
    instance._previous_province_id = None
    if not instance.pk:
        return
    previous = District.objects.filter(pk=instance.pk).values("province_id").first()
    if previous:
        instance._previous_province_id = previous["province_id"]


@receiver([post_save, post_delete], sender=District)
def invalidate_district_cache(sender, instance, **kwargs):
    """Clear the districts cache for the parent province."""
    cache.delete("locations:provinces")
    cache.delete("locations:registration-hierarchy")
    province_ids = {instance.province_id, getattr(instance, "_previous_province_id", None)}
    for province_id in province_ids:
        if province_id:
            cache.delete(f"locations:districts:{province_id}")
    cache.delete("locations:districts:all")
    logger.debug("Invalidated locations:districts cache for province %s", instance.province_id)


@receiver(pre_save, sender=Camp)
def remember_previous_camp_scope(sender, instance, **kwargs):
    instance._previous_district_id = None
    if not instance.pk:
        return
    previous = Camp.objects.filter(pk=instance.pk).values("district_id").first()
    if previous:
        instance._previous_district_id = previous["district_id"]


@receiver([post_save, post_delete], sender=Camp)
def invalidate_camp_cache(sender, instance, **kwargs):
    """Clear the camps cache for the parent district."""
    cache.delete("locations:registration-hierarchy")
    district_ids = {instance.district_id, getattr(instance, "_previous_district_id", None)}
    for district_id in district_ids:
        if district_id:
            cache.delete(f"locations:camps:{district_id}")
    cache.delete("locations:camps:all")
    logger.debug("Invalidated locations:camps cache for district %s", instance.district_id)
