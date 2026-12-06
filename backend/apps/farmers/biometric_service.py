"""Facial biometric matching service — cosine similarity + verification."""

from __future__ import annotations

import math
import logging
from datetime import datetime, timezone

from django.conf import settings
from django.db import transaction

from .models import Farmer

logger = logging.getLogger(__name__)

MATCH_THRESHOLD = getattr(settings, "BIOMETRIC_MATCH_THRESHOLD", 0.85)


def cos_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two equal-length float vectors."""
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def verify_against_farmer(nrc_number: str, probe_embedding: list[float]) -> dict:
    """Look up farmer by NRC, decrypt stored template, and compare.

    Returns:
        {
            "match": bool,
            "score": float,
            "farmer_id": str | None,
            "farmer_name": str | None,
            "biometric_status": str,
        }
    """
    try:
        farmer = Farmer.objects.get(nrc_number=nrc_number, is_deleted=False)
    except Farmer.DoesNotExist:
        return {
            "match": False,
            "score": 0.0,
            "farmer_id": None,
            "farmer_name": None,
            "biometric_status": "NOT_FOUND",
        }

    status = farmer.biometric_status
    if status == Farmer.BiometricStatus.NONE:
        return {
            "match": False,
            "score": 0.0,
            "farmer_id": str(farmer.id),
            "farmer_name": farmer.full_name,
            "biometric_status": status,
        }

    from utils.crypto import embedding_from_storage

    stored = embedding_from_storage(farmer.face_template)
    if stored is None:
        return {
            "match": False,
            "score": 0.0,
            "farmer_id": str(farmer.id),
            "farmer_name": farmer.full_name,
            "biometric_status": "CORRUPT_TEMPLATE",
        }

    score = cos_similarity(probe_embedding, stored)
    matched = score >= MATCH_THRESHOLD

    if matched:
        farmer.biometric_last_verified_at = datetime.now(timezone.utc)
        farmer.save(update_fields=["biometric_last_verified_at"])

    return {
        "match": matched,
        "score": round(score, 6),
        "farmer_id": str(farmer.id),
        "farmer_name": farmer.full_name,
        "biometric_status": status,
    }


@transaction.atomic
def enroll_farmer(farmer: Farmer, embedding: list[float]) -> Farmer:
    """Store a facial embedding for a farmer (self-enrollment)."""
    from utils.crypto import embedding_to_storage

    farmer.face_template = embedding_to_storage(embedding)
    farmer.biometric_status = Farmer.BiometricStatus.SELF_ENROLLED
    farmer.biometric_enrolled_at = datetime.now(timezone.utc)
    farmer.save(
        update_fields=[
            "face_template",
            "biometric_status",
            "biometric_enrolled_at",
        ]
    )
    logger.info(
        "Biometric self-enrollment: farmer=%s nrc=%s",
        farmer.id,
        farmer.nrc_number,
    )
    return farmer


@transaction.atomic
def perform_handshake(farmer: Farmer, verified_by) -> Farmer:
    """An officer confirms a self-enrolled farmer's identity (Trust Handshake)."""
    if farmer.biometric_status != Farmer.BiometricStatus.SELF_ENROLLED:
        raise ValueError(
            f"Handshake requires SELF_ENROLLED status, got {farmer.biometric_status}"
        )

    farmer.biometric_status = Farmer.BiometricStatus.VERIFIED
    farmer.biometric_verified_by = verified_by
    farmer.save(
        update_fields=[
            "biometric_status",
            "biometric_verified_by",
        ]
    )
    logger.info(
        "Biometric handshake: farmer=%s verified_by=%s",
        farmer.id,
        verified_by.id,
    )
    return farmer
