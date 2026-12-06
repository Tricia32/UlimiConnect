"""Seed Zambia province, district, and camp data from the bundled fixture."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.farmers.models import Camp, District, Province


class Command(BaseCommand):
    help = "Populate Zambia provinces, districts, and camps used by location dropdowns"

    def add_arguments(self, parser):
        default_fixture = Path(__file__).resolve().parents[2] / "fixtures" / "zambia_locations.json"
        parser.add_argument(
            "--fixture",
            default=str(default_fixture),
            help="Path to the Zambia location fixture JSON file.",
        )

    def handle(self, *args, **options):
        fixture_path = Path(options["fixture"]).expanduser().resolve()
        if not fixture_path.exists():
            raise CommandError(f"Fixture not found: {fixture_path}")

        try:
            payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandError(f"Invalid JSON fixture: {exc}") from exc

        grouped = {
            "farmers.province": [],
            "farmers.district": [],
            "farmers.camp": [],
        }
        for item in payload:
            model_name = item.get("model")
            if model_name in grouped:
                grouped[model_name].append(item)

        if not grouped["farmers.province"]:
            raise CommandError("The fixture does not contain any province records.")

        province_pk_map: dict[str, Province] = {}
        district_pk_map: dict[str, District] = {}
        created_counts = {"provinces": 0, "districts": 0, "camps": 0}
        duplicate_camp_codes = self._duplicate_values(
            record.get("fields", {}).get("camp_code") for record in grouped["farmers.camp"]
        )

        with transaction.atomic():
            for record in grouped["farmers.province"]:
                fields = record.get("fields", {})
                province_name = str(fields.get("name", "")).strip()
                province_code = str(fields.get("code", "")).strip()
                province = Province.objects.filter(name=province_name).first()
                if province is None and province_code:
                    province = Province.objects.filter(code=province_code).first()
                created = province is None
                if province is None:
                    province = Province(name=province_name)
                province.code = province_code
                province.save()
                province_pk_map[str(record.get("pk"))] = province
                created_counts["provinces"] += int(created)

            for record in grouped["farmers.district"]:
                fields = record.get("fields", {})
                province = province_pk_map.get(str(fields.get("province")))
                if province is None:
                    raise CommandError(
                        f"District '{fields.get('name')}' references missing province '{fields.get('province')}'."
                    )

                district_name = str(fields.get("name", "")).strip()
                district_code = str(fields.get("code", "")).strip()
                district = District.objects.filter(name=district_name, province=province).first()
                if district is None and district_code:
                    district = District.objects.filter(code=district_code).first()
                created = district is None
                if district is None:
                    district = District(name=district_name, province=province)
                district.name = district_name
                district.province = province
                district.code = district_code
                district.save()
                district_pk_map[str(record.get("pk"))] = district
                created_counts["districts"] += int(created)

            for record in grouped["farmers.camp"]:
                fields = record.get("fields", {})
                district = district_pk_map.get(str(fields.get("district")))
                if district is None:
                    raise CommandError(
                        f"Camp '{fields.get('name')}' references missing district '{fields.get('district')}'."
                    )

                camp_name = str(fields.get("name", "")).strip()
                camp_code = self._resolve_camp_code(
                    district=district,
                    camp_name=camp_name,
                    raw_code=self._nullable_str(fields.get("camp_code")),
                    duplicate_codes=duplicate_camp_codes,
                )
                camp = Camp.objects.filter(name=camp_name, district=district).first()
                if camp is None and camp_code:
                    camp = Camp.objects.filter(camp_code=camp_code).first()
                created = camp is None
                if camp is None:
                    camp = Camp(name=camp_name, district=district)
                camp.name = camp_name
                camp.district = district
                camp.camp_code = camp_code
                camp.approximate_centroid_lat = self._nullable_decimal(fields.get("approximate_centroid_lat"))
                camp.approximate_centroid_lng = self._nullable_decimal(fields.get("approximate_centroid_lng"))
                camp.save()
                created_counts["camps"] += int(created)

        totals = {
            "provinces": Province.objects.count(),
            "districts": District.objects.count(),
            "camps": Camp.objects.count(),
        }

        self.stdout.write(self.style.SUCCESS("Zambia location seed complete."))
        self.stdout.write(
            "Created: "
            f"{created_counts['provinces']} provinces, "
            f"{created_counts['districts']} districts, "
            f"{created_counts['camps']} camps"
        )
        self.stdout.write(
            "Totals: "
            f"{totals['provinces']} provinces, "
            f"{totals['districts']} districts, "
            f"{totals['camps']} camps"
        )

    @staticmethod
    def _nullable_str(value):
        if value in (None, ""):
            return None
        return str(value).strip()

    @staticmethod
    def _nullable_decimal(value):
        if value in (None, ""):
            return None
        return Decimal(str(value))

    @staticmethod
    def _duplicate_values(values):
        counts: dict[str, int] = {}
        duplicates: set[str] = set()
        for value in values:
            if value in (None, ""):
                continue
            normalized = str(value).strip()
            counts[normalized] = counts.get(normalized, 0) + 1
            if counts[normalized] > 1:
                duplicates.add(normalized)
        return duplicates

    def _resolve_camp_code(self, *, district, camp_name, raw_code, duplicate_codes):
        if raw_code and raw_code not in duplicate_codes:
            return raw_code

        district_code = (district.code or district.name[:6]).upper()
        district_tokens = {
            token
            for token in re.split(r"[^A-Z0-9]+", district.name.upper())
            if token
        }
        camp_tokens = [
            token
            for token in re.split(r"[^A-Z0-9]+", camp_name.upper())
            if token and token not in district_tokens and token != "CAMP"
        ]
        suffix = "".join(token[0] for token in camp_tokens) or "CMP"
        base_code = f"{district_code}-{suffix}"[:20]
        candidate = base_code
        counter = 2
        while Camp.objects.filter(camp_code=candidate).exclude(name=camp_name, district=district).exists():
            tail = f"-{counter}"
            candidate = f"{base_code[:20 - len(tail)]}{tail}"
            counter += 1
        return candidate