"""AI Application Footprint Assessment calculator & comparison helpers.

Reuses EcoGen Insight's existing estimator and regional carbon-intensity service.
Every output is explicitly labeled 'estimated' with documented assumptions.
"""

from __future__ import annotations

from typing import Any

from backend.config import Settings
from backend.sustainability.estimator import estimate_impact
from backend.sustainability.methodology import PROVENANCE_ESTIMATED

# Reference USD pricing per 1,000 tokens by model-size tier (illustrative assumption).
MODEL_SIZE_TIERS: dict[str, dict[str, Any]] = {
    "edge-tiny": {
        "label": "Small / Edge (<3B class)",
        "cost_in_per_1k_usd": 0.00005,
        "cost_out_per_1k_usd": 0.00010,
    },
    "efficient-small": {
        "label": "Compact Hosted (7B–8B / mini / flash-lite)",
        "cost_in_per_1k_usd": 0.00015,
        "cost_out_per_1k_usd": 0.00060,
    },
    "balanced-medium": {
        "label": "Balanced Mid-Tier (14B–32B / flash-pro)",
        "cost_in_per_1k_usd": 0.00080,
        "cost_out_per_1k_usd": 0.00240,
    },
    "large-flagship": {
        "label": "Large Flagship (70B+ / frontier)",
        "cost_in_per_1k_usd": 0.00250,
        "cost_out_per_1k_usd": 0.01000,
    },
}

DAYS_PER_MONTH = 30
DAYS_PER_YEAR = 365


def calculate_application_footprint(
    *,
    model_size: str,
    requests_per_day: int,
    avg_input_tokens: int,
    avg_output_tokens: int,
    carbon_intensity_gco2_kwh: float,
    carbon_intensity_source: str,
    settings: Settings,
) -> dict[str, Any]:
    """Compute monthly (30d) and yearly (365d) estimated footprint for an AI app."""
    if model_size not in MODEL_SIZE_TIERS:
        raise ValueError(f"Unsupported model_size '{model_size}'. Choose one of: {', '.join(MODEL_SIZE_TIERS)}.")
    if requests_per_day <= 0:
        raise ValueError("requests_per_day must be greater than zero.")
    if avg_input_tokens < 0 or avg_output_tokens < 0:
        raise ValueError("Token counts must be non-negative.")

    tier_info = MODEL_SIZE_TIERS[model_size]
    per_req = estimate_impact(
        input_tokens=avg_input_tokens,
        output_tokens=avg_output_tokens,
        energy_tier=model_size,
        cost_in_per_1k_usd=tier_info["cost_in_per_1k_usd"],
        cost_out_per_1k_usd=tier_info["cost_out_per_1k_usd"],
        token_source=PROVENANCE_ESTIMATED,
        settings=settings,
        is_simulated=False,
        carbon_intensity_kg_per_kwh_override=carbon_intensity_gco2_kwh / 1000.0,
    )

    monthly_reqs = requests_per_day * DAYS_PER_MONTH
    yearly_reqs = requests_per_day * DAYS_PER_YEAR

    e_req = per_req.energy_kwh or 0.0
    c_req = per_req.carbon_kg_co2e or 0.0
    w_req = per_req.water_liters
    cost_req = per_req.estimated_cost_usd

    return {
        "per_request_energy_kwh": e_req,
        "per_request_co2e_kg": c_req,
        "monthly_requests": monthly_reqs,
        "yearly_requests": yearly_reqs,
        "monthly_energy_kwh": round(e_req * monthly_reqs, 4),
        "yearly_energy_kwh": round(e_req * yearly_reqs, 4),
        "monthly_co2e_kg": round(c_req * monthly_reqs, 4),
        "yearly_co2e_kg": round(c_req * yearly_reqs, 4),
        "monthly_water_liters": round(w_req * monthly_reqs, 2) if w_req is not None else None,
        "yearly_water_liters": round(w_req * yearly_reqs, 2) if w_req is not None else None,
        "monthly_cost_usd": round(cost_req * monthly_reqs, 2) if cost_req is not None else None,
        "yearly_cost_usd": round(cost_req * yearly_reqs, 2) if cost_req is not None else None,
        "carbon_intensity_gco2_kwh": round(carbon_intensity_gco2_kwh, 2),
        "carbon_intensity_source": carbon_intensity_source,
        "data_quality": "estimated (scenario assessment)",
    }


def compare_assessments(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Compare two saved assessments using Assessment A as the stated baseline."""
    def _delta(key: str) -> float | None:
        va, vb = a.get(key), b.get(key)
        if va is None or vb is None:
            return None
        return round(float(vb) - float(va), 4)

    def _pct(key: str) -> float | None:
        va, vb = a.get(key), b.get(key)
        if va is None or vb is None or float(va) == 0:
            return None
        return round(((float(va) - float(vb)) / float(va)) * 100.0, 2)

    return {
        "baseline_assessment_id": a["assessment_id"],
        "baseline_app_name": a["app_name"],
        "compared_assessment_id": b["assessment_id"],
        "compared_app_name": b["app_name"],
        "label": "estimated comparison",
        "yearly_energy_diff_kwh": _delta("yearly_energy_kwh"),
        "yearly_energy_reduction_pct": _pct("yearly_energy_kwh"),
        "yearly_co2e_diff_kg": _delta("yearly_co2e_kg"),
        "yearly_co2e_reduction_pct": _pct("yearly_co2e_kg"),
        "yearly_water_diff_liters": _delta("yearly_water_liters"),
        "yearly_cost_diff_usd": _delta("yearly_cost_usd"),
        "yearly_cost_reduction_pct": _pct("yearly_cost_usd"),
        "note": (
            f"Savings percentages use '{a['app_name']}' ({a['assessment_id']}) as the baseline. "
            "All values are estimated from user-provided inputs and documented reference factors."
        ),
    }


_TIER_ORDER = ("edge-tiny", "efficient-small", "balanced-medium", "large-flagship")


def recommend_strategies(
    *,
    model_size: str,
    requests_per_day: int,
    avg_input_tokens: int,
    avg_output_tokens: int,
    carbon_intensity_gco2_kwh: float,
    carbon_intensity_source: str,
    baseline_footprint: dict[str, Any],
    settings: Settings,
    low_carbon_ref_gco2_kwh: float | None = None,
    low_carbon_ref_label: str = "illustrative low-carbon grid (50 gCO2e/kWh assumption)",
) -> list[dict[str, Any]]:
    """Compute estimated per-strategy yearly savings from user inputs & stated assumptions.

    Every strategy uses the current assessment footprint as its stated baseline and
    explicitly labels outputs as 'estimated'.
    """
    base_e = float(baseline_footprint["yearly_energy_kwh"])
    base_c = float(baseline_footprint["yearly_co2e_kg"])
    base_cost = baseline_footprint.get("yearly_cost_usd")
    strategies: list[dict[str, Any]] = []

    def _entry(
        strategy_id: str,
        title: str,
        assumption: str,
        new_fp: dict[str, Any],
        effort: str,
        note: str = "",
    ) -> dict[str, Any]:
        new_e = float(new_fp["yearly_energy_kwh"])
        new_c = float(new_fp["yearly_co2e_kg"])
        new_cost = new_fp.get("yearly_cost_usd")
        e_saved = round(max(0.0, base_e - new_e), 4)
        c_saved = round(max(0.0, base_c - new_c), 4)
        c_pct = round((c_saved / base_c) * 100.0, 1) if base_c > 0 else 0.0
        cost_saved = (
            round(max(0.0, float(base_cost) - float(new_cost)), 2)
            if (base_cost is not None and new_cost is not None)
            else None
        )
        return {
            "strategy_id": strategy_id,
            "title": title,
            "assumption": assumption,
            "effort": effort,
            "baseline_yearly_co2e_kg": round(base_c, 4),
            "estimated_yearly_energy_saved_kwh": e_saved,
            "estimated_yearly_co2e_saved_kg": c_saved,
            "estimated_reduction_pct": c_pct,
            "estimated_yearly_cost_saved_usd": cost_saved,
            "label": "estimated",
            "note": note,
        }

    # 1. Smaller model (step down one tier if possible)
    tier_idx = _TIER_ORDER.index(model_size)
    if tier_idx > 0:
        smaller = _TIER_ORDER[tier_idx - 1]
        fp_small = calculate_application_footprint(
            model_size=smaller,
            requests_per_day=requests_per_day,
            avg_input_tokens=avg_input_tokens,
            avg_output_tokens=avg_output_tokens,
            carbon_intensity_gco2_kwh=carbon_intensity_gco2_kwh,
            carbon_intensity_source=carbon_intensity_source,
            settings=settings,
        )
        strategies.append(
            _entry(
                "smaller_model",
                f"Right-size to '{smaller}' tier",
                f"Assumes moving eligible traffic one tier down from '{model_size}' to '{smaller}' while preserving acceptable task quality.",
                fp_small,
                "Low",
                "Validate output quality on representative prompts before shifting 100% of traffic.",
            )
        )

    # 2. Shorter prompts (25% input token reduction)
    if avg_input_tokens > 0:
        shorter_in = int(round(avg_input_tokens * 0.75))
        fp_in = calculate_application_footprint(
            model_size=model_size,
            requests_per_day=requests_per_day,
            avg_input_tokens=shorter_in,
            avg_output_tokens=avg_output_tokens,
            carbon_intensity_gco2_kwh=carbon_intensity_gco2_kwh,
            carbon_intensity_source=carbon_intensity_source,
            settings=settings,
        )
        strategies.append(
            _entry(
                "shorter_prompts",
                "Shorten prompts & context by 25%",
                f"Assumes trimming average input tokens from {avg_input_tokens} to {shorter_in} via concise templates and tighter RAG retrieval.",
                fp_in,
                "Low",
            )
        )

    # 3. Limit output length (30% output token reduction)
    if avg_output_tokens > 0:
        shorter_out = int(round(avg_output_tokens * 0.70))
        fp_out = calculate_application_footprint(
            model_size=model_size,
            requests_per_day=requests_per_day,
            avg_input_tokens=avg_input_tokens,
            avg_output_tokens=shorter_out,
            carbon_intensity_gco2_kwh=carbon_intensity_gco2_kwh,
            carbon_intensity_source=carbon_intensity_source,
            settings=settings,
        )
        strategies.append(
            _entry(
                "limit_output",
                "Cap output length by 30%",
                f"Assumes setting max_tokens / concise formatting to cut average output tokens from {avg_output_tokens} to {shorter_out}.",
                fp_out,
                "Low",
            )
        )

    # 4. Caching repeated requests (20% cache hit rate assumption)
    cached_rpd = max(1, int(round(requests_per_day * 0.80)))
    if cached_rpd < requests_per_day:
        fp_cache = calculate_application_footprint(
            model_size=model_size,
            requests_per_day=cached_rpd,
            avg_input_tokens=avg_input_tokens,
            avg_output_tokens=avg_output_tokens,
            carbon_intensity_gco2_kwh=carbon_intensity_gco2_kwh,
            carbon_intensity_source=carbon_intensity_source,
            settings=settings,
        )
        strategies.append(
            _entry(
                "caching",
                "Cache repeated prompts (20% hit rate)",
                f"Assumes 20% of daily requests ({requests_per_day - cached_rpd:,}/day) are served from cache without invoking the LLM.",
                fp_cache,
                "Medium",
            )
        )

    # 5. Lower-carbon region (only when current grid intensity is higher than target)
    target_ci = low_carbon_ref_gco2_kwh if low_carbon_ref_gco2_kwh is not None else 50.0
    if carbon_intensity_gco2_kwh > target_ci:
        fp_region = calculate_application_footprint(
            model_size=model_size,
            requests_per_day=requests_per_day,
            avg_input_tokens=avg_input_tokens,
            avg_output_tokens=avg_output_tokens,
            carbon_intensity_gco2_kwh=target_ci,
            carbon_intensity_source=low_carbon_ref_label,
            settings=settings,
        )
        strategies.append(
            _entry(
                "lower_carbon_region",
                "Evaluate a lower-carbon execution region",
                f"Scenario compares current intensity ({carbon_intensity_gco2_kwh:.1f} gCO2e/kWh) against {target_ci:.1f} gCO2e/kWh ({low_carbon_ref_label}).",
                fp_region,
                "High",
                "Scenario estimate only: only applies if the AI provider supports regional workload placement.",
            )
        )

    return strategies
