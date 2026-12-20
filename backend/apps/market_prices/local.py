"""Comparable observations, grouped by crop, place, source and physical measure."""

from decimal import Decimal

from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from .models import MarketPrice

WEIGHT_TO_BAG = {"PER_KG": Decimal(50), "PER_MT": Decimal("0.05"), "50KG_BAG": Decimal(1)}


def comparable_value(row):
    return Decimal(row.price_zmw) * WEIGHT_TO_BAG.get(row.unit, Decimal(1))


def series_key(row):
    return (
        row.commodity,
        row.province,
        row.district,
        row.market_name,
        row.source,
        "50 kg" if row.unit in WEIGHT_TO_BAG else row.get_unit_display(),
    )


def observation_date(row):
    return row.observed_on or (timezone.localdate(row.recorded_at) if row.recorded_at else None)


def local_series(farmer):
    groups = {}
    district = farmer.district_name.casefold() if farmer.district_name else ""
    province = (farmer.province_name or "").casefold()
    rows = (
        MarketPrice.objects.filter(is_active=True, price_zmw__gt=0)
        .annotate(day=Coalesce("observed_on", TruncDate("recorded_at")))
        .filter(day__lte=timezone.localdate())
        .order_by("-day", "-recorded_at")
    )
    for row in rows.iterator():
        group = groups.setdefault(series_key(row), [])
        if len(group) < 7:
            group.append(row)

    def rank(key):
        if district and key[2].casefold() == district:
            return 0
        return 1 if province and key[1].casefold() == province else 2

    return [groups[k][::-1] for k in sorted(groups, key=rank)]
