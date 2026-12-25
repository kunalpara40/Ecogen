"""Tests for sustainability estimation formulas, null handling, and provenance labels."""

from backend.config import Settings
from backend.sustainability.estimator import estimate_impact, estimate_tokens_heuristic
from backend.sustainability.methodology import (
    CALCULATION_METHOD,
    METHODOLOGY_VERSION,
    PROVENANCE_ESTIMATED,
    PROVENANCE_PROVIDER_REPORTED,
    PROVENANCE_UNAVAILABLE,
)


def test_estimate_impact_formula_accuracy():
    settings = Settings(
        database_path=":memory:",
        datacenter_pue=1.2,
        grid_carbon_intensity_kg_per_kwh=0.5,
        enable_water_estimates=True,
        water_liters_per_kwh=2.0,
    )
    est = estimate_impact(
        input_tokens=1000,
        output_tokens=1000,
        energy_tier="efficient-small",  # in=0.00018, out=0.00048
        cost_in_per_1k_usd=0.00015,
        cost_out_per_1k_usd=0.00060,
        token_source=PROVENANCE_PROVIDER_REPORTED,
        settings=settings,
        is_simulated=False,
    )
    expected_energy = round((0.00018 + 0.00048) * 1.2, 8)
    expected_carbon = round(expected_energy * 0.5, 8)
    expected_water = round(expected_energy * 2.0, 6)
    assert est.energy_kwh == expected_energy
    assert est.carbon_kg_co2e == expected_carbon
    assert est.water_liters == expected_water
    assert est.estimated_cost_usd == 0.00075
    assert est.calculation_method == CALCULATION_METHOD
    assert est.methodology_version == METHODOLOGY_VERSION
    assert "estimated" in est.data_quality


def test_missing_tokens_return_unavailable_not_zero():
    settings = Settings(database_path=":memory:")
    est = estimate_impact(
        input_tokens=None,
        output_tokens=100,
        energy_tier="efficient-small",
        cost_in_per_1k_usd=0.001,
        cost_out_per_1k_usd=0.002,
        token_source=PROVENANCE_UNAVAILABLE,
        settings=settings,
    )
    assert est.energy_kwh is None
    assert est.carbon_kg_co2e is None
    assert est.water_liters is None
    assert est.data_quality == PROVENANCE_UNAVAILABLE


def test_water_disabled_returns_none():
    settings = Settings(database_path=":memory:", enable_water_estimates=False)
    est = estimate_impact(
        input_tokens=500,
        output_tokens=500,
        energy_tier="edge-tiny",
        cost_in_per_1k_usd=0.0,
        cost_out_per_1k_usd=0.0,
        token_source=PROVENANCE_ESTIMATED,
        settings=settings,
    )
    assert est.energy_kwh is not None and est.energy_kwh > 0
    assert est.water_liters is None


def test_token_heuristic_handles_empty_and_text():
    assert estimate_tokens_heuristic("") == 0
    assert estimate_tokens_heuristic("   ") == 0
    assert estimate_tokens_heuristic("hello world") >= 1


def test_methodology_includes_factor_sources_and_assumptions():
    from backend.sustainability.methodology import build_methodology_summary

    summary = build_methodology_summary(Settings(database_path=":memory:"))
    assert "factor_sources" in summary
    assert set(summary["factor_sources"].keys()) == {
        "energy_per_token",
        "datacenter_pue",
        "grid_carbon_intensity",
        "water_intensity",
    }
    assert summary["factor_sources"]["energy_per_token"]["status"] == "assumption"
    assert summary["factor_sources"]["datacenter_pue"]["status"] == "assumption"
    assert summary["factor_sources"]["water_intensity"]["status"] == "assumption"
    assert len(summary["assumptions_to_verify"]) >= 4
