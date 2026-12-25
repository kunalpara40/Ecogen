"""Per-request sustainability estimator with strict provenance and null handling."""

from __future__ import annotations

from dataclasses import dataclass

from backend.config import Settings

from .methodology import (
    CALCULATION_METHOD,
    METHODOLOGY_VERSION,
    MODEL_ENERGY_FACTORS,
    PROVENANCE_ESTIMATED,
    PROVENANCE_PROVIDER_REPORTED,
    PROVENANCE_UNAVAILABLE,
)


@dataclass(frozen=True)
class SustainabilityEstimate:
    energy_kwh: float | None
    carbon_kg_co2e: float | None
    water_liters: float | None
    estimated_cost_usd: float | None
    metric_source: str
    calculation_method: str
    methodology_version: str
    data_quality: str


def estimate_impact(
    *,
    input_tokens: int | None,
    output_tokens: int | None,
    energy_tier: str,
    cost_in_per_1k_usd: float | None,
    cost_out_per_1k_usd: float | None,
    token_source: str,
    settings: Settings,
    is_simulated: bool = False,
    carbon_intensity_kg_per_kwh_override: float | None = None,
) -> SustainabilityEstimate:
    """Estimate energy, carbon, water, and cost from token counts.

    Missing or invalid token counts yield None (unavailable), never fabricated zeros.
    """
    if (
        input_tokens is None
        or output_tokens is None
        or input_tokens < 0
        or output_tokens < 0
    ):
        return SustainabilityEstimate(
            energy_kwh=None,
            carbon_kg_co2e=None,
            water_liters=None,
            estimated_cost_usd=None,
            metric_source=PROVENANCE_UNAVAILABLE,
            calculation_method=CALCULATION_METHOD,
            methodology_version=METHODOLOGY_VERSION,
            data_quality=PROVENANCE_UNAVAILABLE,
        )

    factor = MODEL_ENERGY_FACTORS.get(energy_tier)
    if factor is None:
        return SustainabilityEstimate(
            energy_kwh=None,
            carbon_kg_co2e=None,
            water_liters=None,
            estimated_cost_usd=None,
            metric_source=PROVENANCE_UNAVAILABLE,
            calculation_method=CALCULATION_METHOD,
            methodology_version=METHODOLOGY_VERSION,
            data_quality=PROVENANCE_UNAVAILABLE,
        )

    pue = max(settings.datacenter_pue, 1.0)
    grid_ci = (
        max(carbon_intensity_kg_per_kwh_override, 0.0)
        if carbon_intensity_kg_per_kwh_override is not None
        else max(settings.grid_carbon_intensity_kg_per_kwh, 0.0)
    )

    it_energy = (
        (input_tokens / 1000.0) * factor.input_kwh_per_1k_tokens
        + (output_tokens / 1000.0) * factor.output_kwh_per_1k_tokens
    )
    energy_kwh = round(it_energy * pue, 8)
    carbon_kg_co2e = round(energy_kwh * grid_ci, 8)

    water_liters: float | None = None
    if settings.enable_water_estimates and settings.water_liters_per_kwh >= 0:
        water_liters = round(energy_kwh * settings.water_liters_per_kwh, 6)

    cost_usd: float | None = None
    if cost_in_per_1k_usd is not None and cost_out_per_1k_usd is not None:
        cost_usd = round(
            (input_tokens / 1000.0) * cost_in_per_1k_usd
            + (output_tokens / 1000.0) * cost_out_per_1k_usd,
            6,
        )

    if is_simulated:
        data_quality = "estimated (simulated demo)"
        metric_source = f"{PROVENANCE_ESTIMATED}:demo_simulation"
    elif token_source == PROVENANCE_PROVIDER_REPORTED:
        data_quality = "estimated (provider-reported tokens)"
        metric_source = f"{PROVENANCE_ESTIMATED}:provider_tokens_factor_model"
    else:
        data_quality = "estimated (approximate tokens)"
        metric_source = f"{PROVENANCE_ESTIMATED}:heuristic_tokens_factor_model"

    return SustainabilityEstimate(
        energy_kwh=energy_kwh,
        carbon_kg_co2e=carbon_kg_co2e,
        water_liters=water_liters,
        estimated_cost_usd=cost_usd,
        metric_source=metric_source,
        calculation_method=CALCULATION_METHOD,
        methodology_version=METHODOLOGY_VERSION,
        data_quality=data_quality,
    )


def estimate_tokens_heuristic(text: str) -> int:
    """Lightweight fallback token estimate (~4 characters per token)."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, (len(stripped) + 3) // 4)
