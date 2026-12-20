"""PricePulse market price models."""
from __future__ import annotations

import uuid
from decimal import Decimal

from django.db import models


class MarketPrice(models.Model):
    """Canonical market price snapshot used by PricePulse."""

    class Commodity(models.TextChoices):
        BEANS = "BEANS", "Beans"
        MAIZE = "MAIZE", "Maize"
        GROUNDNUTS = "GROUNDNUTS", "Groundnuts"
        CASSAVA = "CASSAVA", "Cassava"
        SOYA_BEANS = "SOYA_BEANS", "Soya Beans"
        SUNFLOWER = "SUNFLOWER", "Sunflower"
        WHEAT = "WHEAT", "Wheat"

    class Source(models.TextChoices):
        FARM = "FARM", "Farm gate"
        MARKET = "MARKET", "Town market"
        REFERENCE = "REFERENCE", "Reference price"
        ZNFU_MARKET = "ZNFU_MARKET", "ZNFU Market"
        COMESA_REGIONAL = "COMESA_REGIONAL", "COMESA Regional"
        PLATFORM_HISTORICAL = "PLATFORM_HISTORICAL", "Ulimi Connect historical"

    class Unit(models.TextChoices):
        MEDA = "MEDA", "meda (5 L)"
        PER_KG = "PER_KG", "Per KG"
        PER_MT = "PER_MT", "Per MT"
        BAG_50KG = "50KG_BAG", "50KG Bag"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    commodity = models.CharField(max_length=32, choices=Commodity.choices)
    source = models.CharField(max_length=32, choices=Source.choices)
    price_zmw = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=16, choices=Unit.choices, default=Unit.BAG_50KG)
    district = models.CharField(max_length=80, blank=True)
    market_name = models.CharField(max_length=100, blank=True)
    observed_on = models.DateField(null=True, blank=True)
    province = models.CharField(max_length=50, blank=True)
    season = models.CharField(max_length=20)
    recorded_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        app_label = "market_prices"
        db_table = "market_prices"
        ordering = ["-recorded_at"]
        indexes = [
            models.Index(fields=["commodity", "source", "recorded_at"], name="idx_pricepulse_lookup"),
        ]

    def __str__(self) -> str:
        return f"{self.get_commodity_display()} — {self.price_zmw} ZMW ({self.get_source_display()})"

    @property
    def price_per_kg(self) -> Decimal | None:
        from .local import WEIGHT_TO_BAG, comparable_value
        return comparable_value(self) / 50 if self.unit in WEIGHT_TO_BAG else None

    @property
    def date(self):
        """Backward-compatible alias for older consumers."""
        return self.recorded_at.date()

    @property
    def created_at(self):
        """Backward-compatible alias for older consumers."""
        return self.recorded_at

    @property
    def currency(self) -> str:
        """Backward-compatible alias for older consumers."""
        return "ZMW"

    @property
    def market(self) -> str:
        """Backward-compatible alias for older consumers."""
        return self.get_source_display()


class PriceAlert(models.Model):
    """Triggered PricePulse alert for a farmer."""

    class AlertType(models.TextChoices):
        ABOVE_THRESHOLD = "ABOVE_THRESHOLD", "Above Threshold"
        BELOW_THRESHOLD = "BELOW_THRESHOLD", "Below Threshold"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey("farmers.Farmer", on_delete=models.CASCADE, related_name="price_alerts")
    commodity = models.CharField(max_length=32, choices=MarketPrice.Commodity.choices)
    alert_type = models.CharField(max_length=24, choices=AlertType.choices)
    threshold_pct = models.DecimalField(max_digits=5, decimal_places=2)
    triggered_at = models.DateTimeField(auto_now_add=True)
    message_sent = models.BooleanField(default=False)

    class Meta:
        db_table = "market_price_alerts"
        ordering = ["-triggered_at"]

    def __str__(self) -> str:
        return f"{self.farmer.full_name} — {self.get_commodity_display()} ({self.get_alert_type_display()})"


class ZamaceQuote(models.Model):
    """Exchange observations stay separate from farmer sales and price alerts."""

    id = models.UUIDField(primary_key=True)
    commodity = models.CharField(max_length=100)
    location = models.CharField(max_length=100)
    grade = models.CharField(max_length=32)
    observed_on = models.DateField(db_index=True)
    zmw_per_tonne = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_tonnes = models.DecimalField(max_digits=14, decimal_places=4)
    in_spot_feed = models.BooleanField(default=False)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-observed_on", "commodity", "location", "grade", "id"]
