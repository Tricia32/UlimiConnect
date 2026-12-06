from __future__ import annotations

__all__ = ["FarmerCreditScoringService", "HarvestIQService"]


def __getattr__(name: str):
	if name == "FarmerCreditScoringService":
		from .credit_scoring import FarmerCreditScoringService

		return FarmerCreditScoringService
	if name == "HarvestIQService":
		from .yield_prediction import HarvestIQService

		return HarvestIQService
	raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
