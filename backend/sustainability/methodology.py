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


# Transparent reference tiers for MVP estimation ONLY.
# Output token decoding is typically more compute-intensive than prompt prefill.
# Exact kWh/1k-token coefficients vary widely by hardware, quantization, and batching
# and are therefore explicitly labeled as "assumption" pending verified benchmarks.
MODEL_ENERGY_FACTORS: dict[str, ModelEnergyFactor] = {
    "edge-tiny": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00008,
        output_kwh_per_1k_tokens=0.00022,
        tier_label="ultra-light / small local (<2B-3B class)",
        basis_note="ASSUMPTION — illustrative reference factor for small quantized inference; verify against target hardware telemetry.",
    ),
    "efficient-small": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00018,
        output_kwh_per_1k_tokens=0.00048,
        tier_label="efficient hosted / mid-small (7B-8B mini class)",
        basis_note="ASSUMPTION — illustrative reference factor for compact hosted inference; verify against published model benchmarks.",
    ),
    "balanced-medium": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00042,
        output_kwh_per_1k_tokens=0.00110,
        tier_label="balanced mid-tier (14B-32B / flash-pro class)",
        basis_note="ASSUMPTION — illustrative reference factor for mid-scale reasoning inference; verify against published model benchmarks.",
    ),
    "large-flagship": ModelEnergyFactor(
        input_kwh_per_1k_tokens=0.00095,
        output_kwh_per_1k_tokens=0.00240,
        tier_label="large flagship (70B+ / frontier class)",
        basis_note="ASSUMPTION — illustrative reference factor for frontier-class inference; verify against published model benchmarks.",
    ),
}

# Published authoritative source references (no invented citations or unverified numbers).
# Every default numeric value that is not directly pulled from a live API or verified report
# is explicitly flagged as an "assumption" for the user to check and update in .env.
FACTOR_SOURCES: dict[str, dict[str, str]] = {
    "energy_per_token": {
        "status": "assumption",
        "published_reference": (
            "No single universal published kWh/token figure exists across closed-weight APIs. "
            "Check vendor disclosures and peer-reviewed measurement studies (e.g., EcoLogits methodology, "
            "LLMCarbon, and Luccioni et al. / Hugging Face inference energy studies) for your exact models."
        ),
        "configured_value_note": "Tier values in MODEL_ENERGY_FACTORS are assumptions for relative comparison only.",
    },
    "datacenter_pue": {
        "status": "assumption",
        "published_reference": (
            "Refer to Uptime Institute Global Data Center Survey and cloud provider sustainability reports "
            "(Google, Microsoft, AWS publish annual PUE averages)."
        ),
        "configured_value_note": "Default 1.18 is an assumption; verify against your actual cloud provider's latest published PUE.",
    },
    "grid_carbon_intensity": {
        "status": "live_api_when_configured_else_assumption",
        "published_reference": (
            "Live regional data comes from Electricity Maps API (https://www.electricitymaps.com) when ELECTRICITY_MAPS_API_KEY is set. "
            "For static annual factors, check IEA Emissions Factors, Ember Global Electricity Review, or US EPA eGRID."
        ),
        "configured_value_note": "Default 0.418 kg CO2e/kWh is an assumption unless replaced by live Electricity Maps data or a verified regional factor.",
    },
    "water_intensity": {
        "status": "assumption",
        "published_reference": (
            "Refer to cloud provider Water Usage Effectiveness (WUE) reports and Li et al. "
            "('Making AI Less Thirsty', UC Riverside / UT Arlington) for methodology context."
        ),
        "configured_value_note": "Default 1.80 L/kWh is an assumption combining cooling and electricity generation water use; set ENABLE_WATER_ESTIMATES=false if unsupported.",
    },
}

ASSUMPTIONS_TO_VERIFY: list[str] = [
    "MODEL_ENERGY_FACTORS (edge-tiny, efficient-small, balanced-medium, large-flagship kWh per 1k input/output tokens) — assumption.",
    "DATACENTER_PUE (default 1.18) — assumption; confirm against your cloud provider's latest sustainability report.",
    "GRID_CARBON_INTENSITY_KG_PER_KWH (default 0.418 kg CO2e/kWh) — assumption when Electricity Maps API is not used for a region.",
    "WATER_LITERS_PER_KWH (default 1.80 L/kWh) — assumption; varies strongly by data-center cooling, climate, and power grid.",
    "Strategy reduction percentages in assessments (25% shorter prompts, 30% output cap, 20% cache hit rate) — assumptions.",
    "MODEL_SIZE_TIERS USD token pricing — illustrative assumptions; update with current vendor rate cards.",
]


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
        "factor_sources": FACTOR_SOURCES,
        "assumptions_to_verify": ASSUMPTIONS_TO_VERIFY,
        "limitations": [
            "Per-request hardware utilization, batching, caching, and GPU model vary dynamically in hosted clouds.",
            "Grid carbon intensity fluctuates hourly and varies by data-center region; a configurable average is used.",
            "Water footprint depends on cooling technology, climate, and electricity generation mix; treat water numbers as illustrative.",
            "Embodied carbon of chip manufacturing and network transmission are excluded in MVP v1.0.0.",
            "Token counts may be provider-reported or estimated via character heuristics when omitted by a provider.",
        ],
    }
