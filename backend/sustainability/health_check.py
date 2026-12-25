"""Sustainability Health Check grading engine.

Computes transparent A-F letter grades (0-100) strictly from recorded SQLite
data across four pillars:
  1. Energy Efficiency
  2. Cost Optimization
  3. Renewable / Low-Carbon Energy Usage (grid carbon-intensity proxy)
  4. Model Selection

When data is missing (e.g., 0 requests recorded), pillars honestly return
grade 'N/A' and score None rather than inventing numbers.
"""

from __future__ import annotations

from typing import Any

from backend.config import Settings
from backend.models.manager import ModelManager


def score_to_grade(score: float | None) -> str:
    if score is None:
        return "N/A"
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 68:
        return "C"
    if score >= 55:
        return "D"
    return "F"


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def compute_health_check(
    *,
    summary: dict[str, Any],
    requests: list[dict[str, Any]],
    model_manager: ModelManager,
    settings: Settings,
) -> dict[str, Any]:
    total = int(summary.get("total_requests") or 0)
    successful = [r for r in requests if r.get("status") == "success"]

    if total == 0 or not successful:
        na_pillar = {
            "score": None,
            "grade": "N/A",
            "status": "unavailable",
            "summary": "No successful AI requests recorded in this period.",
            "provenance": "unavailable",
        }
        return {
            "overall_score": None,
            "overall_grade": "N/A",
            "status": "unavailable",
            "evaluated_requests": 0,
            "methodology_note": (
                "Grades are calculated strictly from logged database records. "
                "Send requests through AI Gateway to generate a sustainability health score."
            ),
            "pillars": {
                "energy_efficiency": {**na_pillar, "label": "Energy Efficiency"},
                "cost_optimization": {**na_pillar, "label": "Cost Optimization"},
                "renewable_energy": {**na_pillar, "label": "Renewable Energy Usage"},
                "model_selection": {**na_pillar, "label": "Model Selection"},
            },
        }

    # --- 1. Energy Efficiency (energy saved vs. baseline flagship model) ---
    total_energy = summary.get("total_energy_kwh")
    base_energy = summary.get("baseline_energy_kwh")
    if total_energy is not None and base_energy is not None and base_energy > 0:
        energy_saved_pct = ((base_energy - total_energy) / base_energy) * 100.0
        # 0% saved => 55 pts (D), 50%+ saved => 95-100 pts (A)
        energy_score = round(_clamp(55.0 + energy_saved_pct * 0.75), 1)
        energy_pillar = {
            "label": "Energy Efficiency",
            "score": energy_score,
            "grade": score_to_grade(energy_score),
            "status": "estimated",
            "metric_value": f"{energy_saved_pct:.1f}% saved vs baseline",
            "summary": (
                f"Estimated {energy_saved_pct:.1f}% less inference energy compared with routing all "
                f"requests to {settings.baseline_model_id}."
            ),
            "provenance": "estimated",
        }
    else:
        energy_score = None
        energy_pillar = {
            "label": "Energy Efficiency",
            "score": None,
            "grade": "N/A",
            "status": "unavailable",
            "metric_value": "Unavailable",
            "summary": "Insufficient energy or baseline telemetry to score efficiency.",
            "provenance": "unavailable",
        }

    # --- 2. Cost Optimization (actual est. cost vs. baseline model cost) ---
    baseline_profile = model_manager.get_baseline_profile()
    actual_cost_total = 0.0
    baseline_cost_total = 0.0
    cost_count = 0
    for r in successful:
        in_tok = r.get("input_tokens")
        out_tok = r.get("output_tokens")
        act_cost = r.get("estimated_cost_usd")
        if act_cost is not None and isinstance(in_tok, int) and isinstance(out_tok, int):
            actual_cost_total += float(act_cost)
            baseline_cost_total += (
                (in_tok / 1000.0) * baseline_profile.cost_in_per_1k_usd
                + (out_tok / 1000.0) * baseline_profile.cost_out_per_1k_usd
            )
            cost_count += 1

    if cost_count > 0 and baseline_cost_total > 0:
        cost_saved_pct = ((baseline_cost_total - actual_cost_total) / baseline_cost_total) * 100.0
        cost_score = round(_clamp(55.0 + cost_saved_pct * 0.5), 1)
        cost_pillar = {
            "label": "Cost Optimization",
            "score": cost_score,
            "grade": score_to_grade(cost_score),
            "status": "estimated",
            "metric_value": f"{cost_saved_pct:.1f}% est. cost saved",
            "summary": (
                f"Estimated spend of ${actual_cost_total:.5f} vs ${baseline_cost_total:.5f} "
                f"on baseline ({baseline_profile.model_id})."
            ),
            "provenance": "estimated",
        }
    else:
        cost_score = None
        cost_pillar = {
            "label": "Cost Optimization",
            "score": None,
            "grade": "N/A",
            "status": "unavailable",
            "metric_value": "Unavailable",
            "summary": "Insufficient token or pricing data to calculate cost optimization.",
            "provenance": "unavailable",
        }

    # --- 3. Renewable / Low-Carbon Energy Usage (grid intensity proxy) ---
    ci_values = [
        float(r["carbon_intensity_gco2_kwh"])
        for r in successful
        if r.get("carbon_intensity_gco2_kwh") is not None
    ]
    if not ci_values:
        # Use configured global fallback factor clearly labeled as proxy
        avg_ci = round(settings.grid_carbon_intensity_kg_per_kwh * 1000.0, 1)
        ci_note = "Using configured global-average reference factor (no regional factors logged)."
    else:
        avg_ci = round(sum(ci_values) / len(ci_values), 1)
        ci_note = f"Based on average logged scenario grid intensity across {len(ci_values)} request(s)."

    # Linear proxy: 0 gCO2e/kWh => 100 pts, 600 gCO2e/kWh => 35 pts
    renewable_score = round(_clamp(100.0 - (avg_ci / 600.0) * 65.0), 1)
    renewable_pillar = {
        "label": "Renewable Energy Usage",
        "score": renewable_score,
        "grade": score_to_grade(renewable_score),
        "status": "estimated (proxy)",
        "metric_value": f"{avg_ci:.1f} gCO₂e/kWh avg",
        "summary": (
            f"{ci_note} Lower grid carbon intensity indicates higher renewable/low-carbon share "
            "(proxy only — not verified provider PPA telemetry)."
        ),
        "provenance": "estimated",
    }

    # --- 4. Model Selection (right-sizing + reliability) ---
    low_med_reqs = [r for r in successful if r.get("complexity") in {"low", "medium"}]
    oversized = [
        r for r in low_med_reqs
        if any(tok in str(r.get("selected_model", "")).lower() for tok in ("large", "flagship"))
    ]
    if low_med_reqs:
        right_sized_pct = ((len(low_med_reqs) - len(oversized)) / len(low_med_reqs)) * 100.0
    else:
        right_sized_pct = 100.0

    fail_rate = (summary.get("failed_requests", 0) or 0) / max(total, 1)
    selection_score = round(_clamp(right_sized_pct - fail_rate * 25.0), 1)
    selection_pillar = {
        "label": "Model Selection",
        "score": selection_score,
        "grade": score_to_grade(selection_score),
        "status": "computed",
        "metric_value": f"{right_sized_pct:.1f}% right-sized",
        "summary": (
            f"{len(low_med_reqs) - len(oversized)} of {len(low_med_reqs)} low/medium-complexity request(s) "
            f"avoided large flagship models. Failure rate penalty: {(fail_rate * 100.0):.1f}%."
        ),
        "provenance": "computed_from_logs",
    }

    available_scores = [
        s for s in (energy_score, cost_score, renewable_score, selection_score) if s is not None
    ]
    overall_score = round(sum(available_scores) / len(available_scores), 1) if available_scores else None
    overall_grade = score_to_grade(overall_score)

    return {
        "overall_score": overall_score,
        "overall_grade": overall_grade,
        "status": "estimated",
        "evaluated_requests": len(successful),
        "methodology_note": (
            "Overall grade is the equal-weighted average of available pillars (Energy Efficiency, "
            "Cost Optimization, Renewable Energy proxy via grid carbon intensity, and Model Selection). "
            "Not a certified regulatory ESG rating."
        ),
        "pillars": {
            "energy_efficiency": energy_pillar,
            "cost_optimization": cost_pillar,
            "renewable_energy": renewable_pillar,
            "model_selection": selection_pillar,
        },
    }
