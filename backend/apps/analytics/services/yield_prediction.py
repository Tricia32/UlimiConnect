"""HarvestIQ model-backed yield prediction service."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import re
from typing import Any
from uuid import UUID

import joblib
import pandas as pd
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from utils.audit import log_audit_event


DISTRICT_RAINFALL_MM: dict[str, float] = {
    "Kabwe": 900.0,
    "Kapiri Mposhi": 920.0,
    "Serenje": 980.0,
    "Mkushi": 940.0,
    "Mumbwa": 820.0,
    "Ndola": 1180.0,
    "Kitwe": 1210.0,
    "Masaiti": 1170.0,
    "Mpongwe": 1230.0,
    "Kalulushi": 1190.0,
    "Chipata": 990.0,
    "Katete": 960.0,
    "Lundazi": 1010.0,
    "Petauke": 910.0,
    "Chadiza": 930.0,
    "Mansa": 1130.0,
    "Samfya": 1180.0,
    "Kawambwa": 1160.0,
    "Nchelenge": 1190.0,
    "Chongwe": 810.0,
    "Kafue": 780.0,
    "Rufunsa": 860.0,
    "Luangwa": 700.0,
    "Chinsali": 1040.0,
    "Mpika": 1090.0,
    "Nakonde": 1110.0,
    "Isoka": 1030.0,
    "Kasama": 1290.0,
    "Mbala": 1330.0,
    "Mporokoso": 1270.0,
    "Luwingu": 1240.0,
    "Senga Hill": 1260.0,
    "Solwezi": 1240.0,
    "Kasempa": 1210.0,
    "Mwinilunga": 1300.0,
    "Kabompo": 1230.0,
    "Choma": 660.0,
    "Monze": 640.0,
    "Mazabuka": 690.0,
    "Kalomo": 620.0,
    "Namwala": 610.0,
    "Mongu": 790.0,
    "Senanga": 760.0,
    "Kaoma": 810.0,
    "Kalabo": 770.0,
    "Sesheke": 700.0,
}

PROVINCE_RAINFALL_MM: dict[str, float] = {
    "Central": 900.0,
    "Copperbelt": 1200.0,
    "Eastern": 980.0,
    "Luapula": 1150.0,
    "Lusaka": 820.0,
    "Muchinga": 1050.0,
    "Northern": 1300.0,
    "North-Western": 1250.0,
    "Southern": 650.0,
    "Western": 780.0,
}

BASE_YIELDS: dict[str, float] = {
    "MAIZE": 2200.0,
    "GROUNDNUTS": 800.0,
    "CASSAVA": 12000.0,
    "SOYA": 1100.0,
}

SEASON_PATTERN = re.compile(r"^(?P<start>\d{4})/(?P<end>\d{2}|\d{4})$")


def _season_from_date(value) -> str:
    if value is None:
        current_year = timezone.localdate().year
        return f"{current_year}/{str((current_year + 1) % 100).zfill(2)}"
    year = value.year
    if value.month >= 10:
        return f"{year}/{str((year + 1) % 100).zfill(2)}"
    return f"{year - 1}/{str(year % 100).zfill(2)}"


def _quantize(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _canonical_season(value: str) -> str:
    season = str(value or "").strip()
    match = SEASON_PATTERN.match(season)
    if not match:
        return season
    start_year = int(match.group("start"))
    return f"{start_year}/{str((start_year + 1) % 100).zfill(2)}"


def _season_aliases(value: str) -> set[str]:
    season = str(value or "").strip()
    canonical = _canonical_season(season)
    aliases = {season, canonical}
    match = SEASON_PATTERN.match(canonical)
    if match:
        start_year = int(match.group("start"))
        aliases.add(f"{start_year}/{start_year + 1}")
    return {item for item in aliases if item}


@dataclass
class HistoricalYieldContext:
    average_kg_ha: float
    seasons_count: int


class OpenWeatherService:
    """Fallback rainfall provider until live weather integration is available."""

    @staticmethod
    def get_seasonal_rainfall(district: str, province: str = "") -> float:
        district_name = str(district or "").strip()
        if district_name in DISTRICT_RAINFALL_MM:
            return DISTRICT_RAINFALL_MM[district_name]
        return PROVINCE_RAINFALL_MM.get(str(province or "").strip(), 850.0)


class HarvestIQService:
    CACHE_TTL_SECONDS = 60 * 60 * 24
    _model = None

    @classmethod
    def _model_path(cls) -> Path:
        configured = getattr(settings, "HARVEST_IQ_MODEL_PATH", "")
        if configured:
            return Path(configured)
        base_path = Path(getattr(settings, "BASE_DIR", Path.cwd()))
        return base_path / "apps" / "analytics" / "ml_models" / "model.pkl"

    @classmethod
    def _get_model(cls):
        if cls._model is None:
            model_path = cls._model_path()
            if not model_path.exists():
                raise FileNotFoundError(f"HarvestIQ model not found at {model_path}")
            cls._model = joblib.load(model_path)
        return cls._model

    @staticmethod
    def _farmer_model():
        return __import__("apps.farmers.models", fromlist=["Farmer"]).Farmer

    @staticmethod
    def _yield_prediction_model():
        return __import__("apps.analytics.models", fromlist=["YieldPrediction"]).YieldPrediction

    @staticmethod
    def _normalize_crop(raw_crop: str) -> str:
        value = str(raw_crop or "").strip().upper().replace("-", "_").replace(" ", "_")
        alias_map = {
            "": "MAIZE",
            "GROUNDNUT": "GROUNDNUTS",
            "GROUNDNUTS": "GROUNDNUTS",
            "CASSAVA": "CASSAVA",
            "SOYA": "SOYA",
            "SOYA_BEANS": "SOYA",
            "SOY": "SOYA",
            "MAIZE": "MAIZE",
        }
        return alias_map.get(value, "MAIZE")

    @staticmethod
    def _farmer_service_get(farmer_id: UUID):
        from apps.farmers.services import FarmerService

        return FarmerService.get_farmer(farmer_id)

    @staticmethod
    def _cache_key(farmer_id: UUID, season: str) -> str:
        return f"harvestiq:{farmer_id}:{_canonical_season(season)}"

    @classmethod
    def _farm_size_ha(cls, farmer) -> float:
        value = farmer.total_land_hectares or farmer.cultivated_hectares or 0
        return max(float(value or 0), 0.5)

    @classmethod
    def _planting_month(cls, season: str) -> int:
        try:
            start_year = int(str(season).split("/")[0])
        except (TypeError, ValueError, IndexError):
            start_year = timezone.localdate().year
        return 11 if start_year else 11

    @classmethod
    def _historical_average(cls, farmer) -> HistoricalYieldContext:
        from apps.marketplace.models import ProduceListing

        sold_listings = ProduceListing.objects.filter(
            farmer=farmer, status=ProduceListing.Status.SOLD
        )

        season_totals: dict[str, float] = {}
        for listing in sold_listings:
            quantity_kg = listing.quantity_kg
            if quantity_kg is None or not listing.created_at:
                continue
            season = _season_from_date(listing.created_at.date())
            season_totals.setdefault(season, 0.0)
            season_totals[season] += float(quantity_kg)

        sorted_seasons = sorted(season_totals.keys(), reverse=True)[:3]
        if not sorted_seasons:
            crop_type = cls._normalize_crop(getattr(farmer, "primary_crop", "MAIZE"))
            return HistoricalYieldContext(average_kg_ha=BASE_YIELDS[crop_type], seasons_count=0)

        farm_size = cls._farm_size_ha(farmer)
        kg_ha_values = [season_totals[season] / farm_size for season in sorted_seasons]
        average = sum(kg_ha_values) / len(kg_ha_values)
        return HistoricalYieldContext(average_kg_ha=average, seasons_count=len(sorted_seasons))

    @classmethod
    def _confidence_band(cls, seasons_count: int) -> str:
        if seasons_count >= 3:
            return "HIGH"
        if seasons_count >= 1:
            return "MEDIUM"
        return "LOW"

    @classmethod
    def _risk_flags(
        cls,
        *,
        predicted_kg_ha: float,
        historical_avg_kg_ha: float,
        rainfall_mm: float,
        farmer,
    ) -> list[str]:
        flags: list[str] = []
        if historical_avg_kg_ha > 0 and predicted_kg_ha < (historical_avg_kg_ha * 0.8):
            decline_pct = round((1 - (predicted_kg_ha / historical_avg_kg_ha)) * 100)
            flags.append(f"Below historical average by {decline_pct}%")

        province_name = getattr(farmer, "province_name", "") or getattr(farmer, "province", "")
        normal_rainfall = PROVINCE_RAINFALL_MM.get(province_name, 850.0)
        if rainfall_mm < normal_rainfall * 0.85:
            flags.append("Below normal rainfall expected")

        if not getattr(farmer, "is_verified", False):
            flags.append("Farmer profile not verified")
        return flags

    @classmethod
    def _snapshot(cls, *, farmer, season: str, rainfall_mm: float, historical_avg: float, ndvi: float, input_support: int = 0) -> dict[str, Any]:
        crop_type = cls._normalize_crop(getattr(farmer, "primary_crop", "MAIZE"))
        district = getattr(farmer, "district", "") or "Unknown"
        province = getattr(farmer, "province_name", "") or getattr(farmer, "province", "") or "Unknown"
        return {
            "province": province,
            "district": district,
            "crop_type": crop_type,
            "farm_size_ha": cls._farm_size_ha(farmer),
            "planting_month": cls._planting_month(season),
            "seasonal_rainfall_mm": rainfall_mm,
            "historical_avg_yield_kg": historical_avg,
            "ndvi_score": ndvi,
            "input_support": int(input_support),
        }

    @classmethod
    def predict(cls, farmer_id: UUID, season: str) -> dict:
        normalized_season = _canonical_season(season)
        cache_key = cls._cache_key(farmer_id, normalized_season)
        cached = cache.get(cache_key)
        if isinstance(cached, dict):
            if not cached.get("prediction_id"):
                prediction_model = cls._yield_prediction_model()
                pred_row = prediction_model.objects.filter(
                    farmer_id=farmer_id, season=normalized_season
                ).first()
                if pred_row:
                    cached = {**cached, "prediction_id": str(pred_row.id)}
                    cache.set(cache_key, cached, timeout=cls.CACHE_TTL_SECONDS)
            return cached

        farmer = cls._farmer_service_get(farmer_id)
        historical_context = cls._historical_average(farmer)
        rainfall_mm = OpenWeatherService.get_seasonal_rainfall(farmer.district, getattr(farmer, "province_name", "") or getattr(farmer, "province", ""))
        ndvi = 0.65
        features = cls._snapshot(
            farmer=farmer,
            season=normalized_season,
            rainfall_mm=rainfall_mm,
            historical_avg=historical_context.average_kg_ha,
            ndvi=ndvi,
        )

        model = cls._get_model()
        features_df = pd.DataFrame([features])
        predicted_kg_ha = float(model.predict(features_df)[0])
        farm_size_ha = float(features["farm_size_ha"])
        predicted_total_kg = predicted_kg_ha * farm_size_ha
        confidence_band = cls._confidence_band(historical_context.seasons_count)
        risk_flags = cls._risk_flags(
            predicted_kg_ha=predicted_kg_ha,
            historical_avg_kg_ha=historical_context.average_kg_ha,
            rainfall_mm=rainfall_mm,
            farmer=farmer,
        )

        prediction_model = cls._yield_prediction_model()
        computed_at = timezone.now()
        defaults = {
            "predicted_kg_per_hectare": _quantize(predicted_kg_ha),
            "predicted_total_kg": _quantize(predicted_total_kg),
            "farm_size_ha": _quantize(farm_size_ha),
            "crop_type": str(features["crop_type"]),
            "confidence_band": confidence_band,
            "risk_flags": risk_flags,
            "input_snapshot": features,
        }
        with transaction.atomic():
            prediction, created = prediction_model.objects.get_or_create(
                farmer=farmer,
                season=normalized_season,
                defaults={**defaults, "computed_at": computed_at},
            )
            if not created:
                for field, field_value in defaults.items():
                    setattr(prediction, field, field_value)
                prediction.computed_at = computed_at
                prediction.save(update_fields=[*defaults.keys(), "computed_at", "updated_at"])

        result = {
            "prediction_id": str(prediction.id),
            "farmer_id": str(farmer.id),
            "season": normalized_season,
            "predicted_kg_per_hectare": float(prediction.predicted_kg_per_hectare),
            "predicted_total_kg": float(prediction.predicted_total_kg),
            "farm_size_ha": float(prediction.farm_size_ha),
            "crop_type": prediction.crop_type,
            "confidence_band": prediction.confidence_band,
            "risk_flags": prediction.risk_flags,
            "computed_at": prediction.computed_at.isoformat(),
        }
        cache.set(cache_key, result, timeout=cls.CACHE_TTL_SECONDS)
        log_audit_event(
            "analytics_yield_prediction_computed",
            farmer_id=str(farmer.id),
            season=normalized_season,
            confidence_band=confidence_band,
            risk_flags=risk_flags,
        )
        return result

    @staticmethod
    def _relative_band_margin(band: str) -> float:
        return {"LOW": 0.28, "MEDIUM": 0.18, "HIGH": 0.10}.get(str(band).upper(), 0.25)

    @classmethod
    def confidence_detail(cls, prediction) -> dict[str, Any]:
        """Point estimate + heuristic confidence interval for a stored prediction row."""
        kg_ha = float(prediction.predicted_kg_per_hectare)
        total_kg = float(prediction.predicted_total_kg)
        m = cls._relative_band_margin(prediction.confidence_band)
        return {
            "prediction_id": str(prediction.id),
            "confidence_band": prediction.confidence_band,
            "methodology": "Depth of sales history sets the band; margins are scenario envelopes, not classical CI.",
            "kg_per_hectare": {
                "point": kg_ha,
                "lower": round(kg_ha * (1 - m), 2),
                "upper": round(kg_ha * (1 + m), 2),
                "relative_margin_pct": round(m * 100, 1),
            },
            "predicted_total_kg": {
                "point": total_kg,
                "lower": round(total_kg * (1 - m), 2),
                "upper": round(total_kg * (1 + m), 2),
            },
            "risk_flags": prediction.risk_flags or [],
            "computed_at": prediction.computed_at.isoformat() if prediction.computed_at else None,
            "crop_type": prediction.crop_type,
            "season": prediction.season,
        }

    @classmethod
    def predict_for_district(cls, district: str, season: str) -> dict:
        normalized_season = _canonical_season(season)
        farmer_model = cls._farmer_model()
        farmers = farmer_model.objects.filter(
            Q(district_text__iexact=district)
            | Q(district_ref__name__iexact=district)
            | Q(camp__district__name__iexact=district),
            is_deleted=False,
        ).distinct()

        predictions = [cls.predict(farmer.id, normalized_season) for farmer in farmers]
        total_predicted_mt = sum(item["predicted_total_kg"] for item in predictions) / 1000.0
        farms_at_risk_count = sum(1 for item in predictions if item["risk_flags"])
        recommended_depot_capacity_mt = total_predicted_mt * 1.1

        return {
            "district": district,
            "season": normalized_season,
            "farmers_count": len(predictions),
            "total_predicted_mt": round(total_predicted_mt, 2),
            "farms_at_risk_count": farms_at_risk_count,
            "recommended_depot_capacity_mt": round(recommended_depot_capacity_mt, 2),
        }
