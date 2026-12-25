"""Documented sustainability estimation methodology, assumptions, and provenance labels."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from backend.config import Settings

METHODOLOGY_VERSION = "v1.0.0"
CALCULATION_METHOD = "token_energy_pue_grid_factor_v1"

# Documented provenance labels required by PRD
PROVENANCE_MEASURED = "measured"
PROVENANCE_PROVIDER_REPORTED = "provider_reported"
PROVENANCE_ESTIMATED = "estimated"
PROVENANCE_UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class ModelEnergyFactor:
    """Reference inference energy intensity coefficients (kWh per 1,000 tokens)."""

    input_kwh_per_1k_tokens: float
    output_kwh_per_1k_tokens: float
    tier_label: str
    basis_note: str


# Transparent, literature-inspired reference tiers for MVP estimation ONLY.
# Output token decoding is typically more compute-intensive than prompt prefill.
MODEL_ENERGY_FACTORS: dict[str, ModelEnergyFactor] = {
    "edge-tiny": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00008,
        output_kwh_per_1k_tokens=0.00022,
        tier_label="ultra-light / small local (<2B-3B class)",
        basis_note="Illustrative reference factor for small quantized inference.",
    ),
    "efficient-small": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00018,
        output_kwh_per_1k_tokens=0.00048,
        tier_label="efficient hosted / mid-small (7B-8B mini class)",
        basis_note="Illustrative reference factor for compact hosted inference.",
    ),
    "balanced-medium": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00042,
        output_kwh_per_1k_tokens=0.00110,
        tier_label="balanced mid-tier (14B-32B / flash-pro class)",
        basis_note="Illustrative reference factor for mid-scale reasoning inference.",
    ),
    "large-flagship": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00095,
        output_kwh_per_1k_tokens=0.00240,
        tier_label="large flagship (70B+ / frontier class)",
        basis_note="Illustrative reference factor for frontier-class inference.",
    ),
}


def build_methodology_summary(settings: Settings) -> dict[str, Any]:
    """Return full transparency metadata for API, UI, and ESG reports."""
    return {
        "methodology_version": METHODOLOGY_VERSION,
        "calculation_method": CALCULATION_METHOD,
        "is_certified_esg": False,
        "disclaimer": (
            "EcoGen Insight provides ESG-oriented internal estimates for comparing AI workload efficiency. "
            "Hosted model providers generally do not expose per-request physical electricity or water telemetry; "
            "therefore energy, carbon, and water figures are explicitly labeled as 'estimated' or 'unavailable', "
            "never as directly measured physical telemetry. This output is not a certified regulatory ESG filing."
        ),
        "formulas": {
            "energy_kwh": (
                "((input_tokens / 1000) * input_kwh_per_1k_tokens + "
                "(output_tokens / 1000) * output_kwh_per_1k_tokens) * datacenter_pue"
            ),
            "carbon_kg_co2e": "energy_kwh * grid_carbon_intensity_kg_per_kwh",
            "water_liters": "energy_kwh * water_liters_per_kwh (when ENABLE_WATER_ESTIMATES=true, else null)",
        },
        "parameters": {
            "datacenter_pue": settings.datacenter_pue,
            "grid_carbon_intensity_kg_per_kwh": settings.grid_carbon_intensity_kg_per_kwh,
            "grid_carbon_intensity_source": settings.grid_carbon_intensity_source,
            "enable_water_estimates": settings.enable_water_estimates,
            "water_liters_per_kwh": settings.water_liters_per_kwh if settings.enable_water_estimates else None,
            "water_estimate_source": settings.water_estimate_source,
            "baseline_model_id": settings.baseline_model_id,
        },
        "energy_tiers": {k: asdict(v) for k, v in MODEL_ENERGY_FACTORS.items()},
        "limitations": [
            "Per-request hardware utilization, batching, caching, and GPU model vary dynamically in hosted clouds.",
            "Grid carbon intensity fluctuates hourly and varies by data-center region; a configurable average is used.",
            "Water footprint depends on cooling technology, climate, and electricity generation mix; treat water numbers as illustrative.",
            "Embodied carbon of chip manufacturing and network transmission are excluded in MVP v1.0.0.",
            "Token counts may be provider-reported or estimated via character heuristics when omitted by a provider.",
        ],
    }
