"""Celery tasks for the marketplace."""
from celery import shared_task

from .services import ListingService


@shared_task(name="marketplace.expire_stale_listings")
def expire_stale_listings() -> int:
    """Close listings past their expiry so buyers only see produce that is still on offer."""
    return ListingService.expire_stale()
