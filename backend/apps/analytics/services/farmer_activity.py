"""Build a lightweight activity timeline for a farmer from operational tables."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from apps.cropguard.models import CropGuardDetection
from apps.farmers.models import Farmer
from apps.marketplace.models import ProduceListing
from apps.payments.models import PaymentRecord


def build_farmer_activity_timeline(farmer_id: UUID, *, limit: int = 100) -> list[dict[str, Any]]:
    """Return chronological activity entries (newest first) for dashboards."""
    if not Farmer.objects.filter(pk=farmer_id).exists():
        return []

    events: list[dict[str, Any]] = []

    farmer = Farmer.objects.filter(pk=farmer_id).only("created_at").first()
    if farmer and farmer.created_at:
        events.append(
            {
                "type": "farmer_registered",
                "timestamp": farmer.created_at.isoformat(),
                "summary": "Farmer profile created",
                "ref_id": str(farmer_id),
            }
        )

    chunk = max(1, limit // 4)
    for vod in PaymentRecord.objects.filter(farmer_id=farmer_id).order_by("-created_at")[:chunk]:
        events.append(
            {
                "type": "payment",
                "timestamp": vod.created_at.isoformat() if vod.created_at else None,
                "summary": f"Payment {vod.status} — {vod.amount} {vod.currency}",
                "ref_id": str(vod.id),
                "status": vod.status,
            }
        )

    for listing in ProduceListing.objects.filter(farmer_id=farmer_id).order_by("-created_at")[:chunk]:
        ts = listing.updated_at or listing.created_at
        events.append(
            {
                "type": "listing",
                "timestamp": ts.isoformat() if ts else None,
                "summary": f"Listing {listing.reference_code}: {listing.quantity} {listing.unit} {listing.produce_name} ({listing.status})",
                "ref_id": str(listing.id),
                "status": listing.status,
            }
        )

    for det in CropGuardDetection.objects.filter(farmer_id=farmer_id).order_by("-created_at")[:chunk]:
        events.append(
            {
                "type": "cropguard_detection",
                "timestamp": det.created_at.isoformat() if det.created_at else None,
                "summary": f"Crop report — {det.disease_label} ({det.severity})",
                "ref_id": str(det.id),
                "severity": det.severity,
            }
        )

    events = [e for e in events if e.get("timestamp")]
    events.sort(key=lambda x: x["timestamp"], reverse=True)
    return events[:limit]
