"""Generate realistic synthetic Zambian training data for HarvestIQ."""

from __future__ import annotations

import csv
import random
from pathlib import Path


PROVINCES: dict[str, dict] = {
    "Central": {
        "rainfall_mean": 900,
        "rainfall_std": 110,
        "districts": ["Kabwe", "Kapiri Mposhi", "Serenje", "Mkushi", "Mumbwa"],
        "yield_factor": 1.02,
    },
    "Copperbelt": {
        "rainfall_mean": 1200,
        "rainfall_std": 120,
        "districts": ["Ndola", "Kitwe", "Masaiti", "Mpongwe", "Kalulushi"],
        "yield_factor": 1.08,
    },
    "Eastern": {
        "rainfall_mean": 980,
        "rainfall_std": 100,
        "districts": ["Chipata", "Katete", "Lundazi", "Petauke", "Chadiza"],
        "yield_factor": 1.03,
    },
    "Luapula": {
        "rainfall_mean": 1150,
        "rainfall_std": 130,
        "districts": ["Mansa", "Samfya", "Kawambwa", "Nchelenge"],
        "yield_factor": 1.01,
    },
    "Lusaka": {
        "rainfall_mean": 820,
        "rainfall_std": 90,
        "districts": ["Chongwe", "Kafue", "Rufunsa", "Luangwa"],
        "yield_factor": 0.97,
    },
    "Muchinga": {
        "rainfall_mean": 1050,
        "rainfall_std": 110,
        "districts": ["Chinsali", "Mpika", "Nakonde", "Isoka"],
        "yield_factor": 1.00,
    },
    "Northern": {
        "rainfall_mean": 1300,
        "rainfall_std": 140,
        "districts": ["Kasama", "Mbala", "Mporokoso", "Luwingu", "Senga Hill"],
        "yield_factor": 1.05,
    },
    "North-Western": {
        "rainfall_mean": 1250,
        "rainfall_std": 125,
        "districts": ["Solwezi", "Kasempa", "Mwinilunga", "Kabompo"],
        "yield_factor": 1.06,
    },
    "Southern": {
        "rainfall_mean": 650,
        "rainfall_std": 85,
        "districts": ["Choma", "Monze", "Mazabuka", "Kalomo", "Namwala"],
        "yield_factor": 0.90,
    },
    "Western": {
        "rainfall_mean": 780,
        "rainfall_std": 95,
        "districts": ["Mongu", "Senanga", "Kaoma", "Kalabo", "Sesheke"],
        "yield_factor": 0.94,
    },
}

CROP_WEIGHTS = [
    ("MAIZE", 0.60),
    ("GROUNDNUTS", 0.20),
    ("CASSAVA", 0.10),
    ("SOYA", 0.10),
]

BASE_YIELDS = {
    "MAIZE": 2200.0,
    "GROUNDNUTS": 800.0,
    "CASSAVA": 12000.0,
    "SOYA": 1100.0,
}

OPTIMAL_RAINFALL = {
    "MAIZE": 900.0,
    "GROUNDNUTS": 700.0,
    "CASSAVA": 1000.0,
    "SOYA": 850.0,
}


def _weighted_choice(rng: random.Random) -> str:
    roll = rng.random()
    cumulative = 0.0
    for label, weight in CROP_WEIGHTS:
        cumulative += weight
        if roll <= cumulative:
            return label
    return CROP_WEIGHTS[-1][0]


def _clip(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def _farm_size(rng: random.Random) -> float:
    return round(_clip(rng.gauss(2.0, 1.5), 0.5, 15.0), 2)


def _rainfall(rng: random.Random, province: str) -> float:
    profile = PROVINCES[province]
    return round(_clip(rng.gauss(profile["rainfall_mean"], profile["rainfall_std"]), 420.0, 1500.0), 1)


def _province_base_yield(crop_type: str, province: str) -> float:
    return BASE_YIELDS[crop_type] * PROVINCES[province]["yield_factor"]


def _historical_average(rng: random.Random, crop_type: str, province: str) -> float:
    estimate = _province_base_yield(crop_type, province) * rng.gauss(1.0, 0.12)
    return round(_clip(estimate, BASE_YIELDS[crop_type] * 0.45, BASE_YIELDS[crop_type] * 1.8), 1)


def _rainfall_factor(crop_type: str, rainfall_mm: float) -> float:
    optimal = OPTIMAL_RAINFALL[crop_type]
    deviation = abs(rainfall_mm - optimal) / optimal
    factor = 1.0 - (0.55 * deviation)
    return _clip(factor, 0.55, 1.22)


def generate_training_data(record_count: int = 5000, seed: int = 42) -> Path:
    rng = random.Random(seed)
    output_path = Path(__file__).resolve().parent / "harvest_iq_training_data.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "province",
        "district",
        "crop_type",
        "farm_size_ha",
        "planting_month",
        "seasonal_rainfall_mm",
        "historical_avg_yield_kg",
        "ndvi_score",
        "input_support",
        "yield_kg_per_hectare",
    ]

    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()

        province_names = list(PROVINCES.keys())
        for _ in range(record_count):
            province = rng.choice(province_names)
            district = rng.choice(PROVINCES[province]["districts"])
            crop_type = _weighted_choice(rng)
            farm_size_ha = _farm_size(rng)
            planting_month = rng.randint(10, 12)
            seasonal_rainfall_mm = _rainfall(rng, province)
            historical_avg_yield_kg = _historical_average(rng, crop_type, province)
            ndvi_score = round(_clip(rng.gauss(0.62, 0.12), 0.3, 0.9), 3)
            input_support = 1 if rng.random() < 0.46 else 0

            base_yield = _province_base_yield(crop_type, province)
            expected_yield = (
                base_yield
                * (1 + 0.3 * ndvi_score)
                * (1 + 0.15 * input_support)
                * _rainfall_factor(crop_type, seasonal_rainfall_mm)
                * rng.gauss(1.0, 0.15)
            )
            if rng.random() < 0.05:
                expected_yield *= 0.5

            yield_kg_per_hectare = round(_clip(expected_yield, BASE_YIELDS[crop_type] * 0.2, BASE_YIELDS[crop_type] * 2.4), 1)

            writer.writerow(
                {
                    "province": province,
                    "district": district,
                    "crop_type": crop_type,
                    "farm_size_ha": farm_size_ha,
                    "planting_month": planting_month,
                    "seasonal_rainfall_mm": seasonal_rainfall_mm,
                    "historical_avg_yield_kg": historical_avg_yield_kg,
                    "ndvi_score": ndvi_score,
                    "input_support": input_support,
                    "yield_kg_per_hectare": yield_kg_per_hectare,
                }
            )

    return output_path


if __name__ == "__main__":
    path = generate_training_data()
    print(f"Synthetic training data saved to {path}")