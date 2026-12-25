"""Demo sample data seeder — clearly labeled as sample / estimated, never real telemetry."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.config import Settings
from backend.database.connection import Database
from backend.database.repository import RequestRepository
from backend.sustainability.assessments import (
    MODEL_SIZE_TIERS,
    calculate_application_footprint,
    recommend_strategies,
)
from backend.sustainability.estimator import estimate_impact
from backend.sustainability.methodology import PROVENANCE_ESTIMATED


def seed_demo_data_if_empty(
    *,
    db: Database,
    repo: RequestRepository,
    settings: Settings,
    organisation: str,
) -> bool:
    """Seed clearly labeled sample requests, assessments, and CO2 target when demo org is empty."""
    conn = db.connect()
    try:
        req_count = conn.execute(
            "SELECT COUNT(*) AS c FROM requests WHERE organisation = ?",
            (organisation,),
        ).fetchone()["c"]
        asmt_count = conn.execute(
            "SELECT COUNT(*) AS c FROM app_assessments WHERE organisation = ?",
            (organisation,),
        ).fetchone()["c"]
    finally:
        if not db._is_memory:
            conn.close()

    if req_count > 0 or asmt_count > 0:
        return False

    now = datetime.now(timezone.utc)
    baseline_model_id = settings.baseline_model_id
    ci_gco2 = round(settings.grid_carbon_intensity_kg_per_kwh * 1000.0, 2)
    ci_source = f"Sample scenario assumption ({settings.grid_carbon_intensity_source})"

    sample_requests = [
        ("sample_req_01", 4, "explanation", "low", "eco_first", "edge-tiny", 45, 110, "FR", 55.0),
        ("sample_req_02", 3, "classification", "low", "balanced", "edge-tiny", 85, 25, "DE", ci_gco2),
        ("sample_req_03", 2, "summarization", "medium", "balanced", "efficient-small", 420, 180, "DE", ci_gco2),
        ("sample_req_04", 1, "coding", "medium", "balanced", "balanced-medium", 310, 260, "GB", 220.0),
        ("sample_req_05", 0, "reasoning", "high", "quality_first", "large-flagship", 680, 410, "DE", ci_gco2),
    ]

    for req_id, days_ago, task_cat, complexity, policy, tier, in_tok, out_tok, region, reg_ci in sample_requests:
        tier_info = MODEL_SIZE_TIERS[tier]
        est = estimate_impact(
            input_tokens=in_tok,
            output_tokens=out_tok,
            energy_tier=tier,
            cost_in_per_1k_usd=tier_info["cost_in_per_1k_usd"],
            cost_out_per_1k_usd=tier_info["cost_out_per_1k_usd"],
            token_source=PROVENANCE_ESTIMATED,
            settings=settings,
            is_simulated=True,
            carbon_intensity_kg_per_kwh_override=reg_ci / 1000.0,
        )
        base_info = MODEL_SIZE_TIERS["large-flagship"]
        base_est = estimate_impact(
            input_tokens=in_tok,
            output_tokens=out_tok,
            energy_tier="large-flagship",
            cost_in_per_1k_usd=base_info["cost_in_per_1k_usd"],
            cost_out_per_1k_usd=base_info["cost_out_per_1k_usd"],
            token_source=PROVENANCE_ESTIMATED,
            settings=settings,
            is_simulated=True,
            carbon_intensity_kg_per_kwh_override=reg_ci / 1000.0,
        )
        repo.save_request(
            {
                "request_id": req_id,
                "session_id": "sample_demo_seed",
                "timestamp": (now - timedelta(days=days_ago)).isoformat(),
                "prompt_ref": f"[SAMPLE] Demo {task_cat} request",
                "prompt_storage_mode": "metadata_only",
                "prompt_chars": in_tok * 4,
                "task_category": task_cat,
                "complexity": complexity,
                "routing_policy": policy,
                "selected_model": f"sample-{tier}",
                "provider": "sample-demo",
                "routing_reason": f"[SAMPLE DATA] Illustrative {complexity}-complexity '{task_cat}' routing record.",
                "routing_metadata": {"sample": True},
                "fallback_used": False,
                "router_overhead_ms": 0.4,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "token_source": PROVENANCE_ESTIMATED,
                "latency_ms": 380.0,
                "status": "success",
                "error_message": None,
                "energy_kwh": est.energy_kwh,
                "carbon_kg_co2e": est.carbon_kg_co2e,
                "water_liters": est.water_liters,
                "estimated_cost_usd": est.estimated_cost_usd,
                "baseline_model": baseline_model_id,
                "baseline_energy_kwh": base_est.energy_kwh,
                "baseline_carbon_kg_co2e": base_est.carbon_kg_co2e,
                "baseline_water_liters": base_est.water_liters,
                "metric_source": "estimated:sample_demo",
                "calculation_method": est.calculation_method,
                "methodology_version": est.methodology_version,
                "data_quality": "estimated (sample demo)",
                "is_simulated": True,
                "execution_region": region,
                "region_label_type": "sample_scenario",
                "carbon_intensity_gco2_kwh": reg_ci,
                "carbon_intensity_source": ci_source,
                "organisation": organisation,
            }
        )

    sample_apps: list[dict[str, Any]] = [
        ("asmt_sample_claims", "[Sample] Claims Summarizer", "large-flagship", 1200, 600, 350, "DE", ci_gco2),
        ("asmt_sample_faq", "[Sample] Policy FAQ Assistant", "efficient-small", 1200, 220, 140, "FR", 55.0),
    ]
    conn = db.connect()
    try:
        for asmt_id, app_name, size, rpd, in_tok, out_tok, region, reg_ci in sample_apps:
            calc = calculate_application_footprint(
                model_size=size,
                requests_per_day=rpd,
                avg_input_tokens=in_tok,
                avg_output_tokens=out_tok,
                carbon_intensity_gco2_kwh=reg_ci,
                carbon_intensity_source=ci_source,
                settings=settings,
            )
            strategies = recommend_strategies(
                model_size=size,
                requests_per_day=rpd,
                avg_input_tokens=in_tok,
                avg_output_tokens=out_tok,
                carbon_intensity_gco2_kwh=reg_ci,
                carbon_intensity_source=ci_source,
                baseline_footprint=calc,
                settings=settings,
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO app_assessments (
                    assessment_id, organisation, app_name, model_size,
                    requests_per_day, avg_input_tokens, avg_output_tokens, region,
                    carbon_intensity_gco2_kwh, carbon_intensity_source,
                    monthly_energy_kwh, yearly_energy_kwh,
                    monthly_co2e_kg, yearly_co2e_kg,
                    monthly_water_liters, yearly_water_liters,
                    monthly_cost_usd, yearly_cost_usd,
                    data_quality, strategies_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asmt_id,
                    organisation,
                    app_name,
                    size,
                    rpd,
                    in_tok,
                    out_tok,
                    region,
                    calc["carbon_intensity_gco2_kwh"],
                    calc["carbon_intensity_source"],
                    calc["monthly_energy_kwh"],
                    calc["yearly_energy_kwh"],
                    calc["monthly_co2e_kg"],
                    calc["yearly_co2e_kg"],
                    calc["monthly_water_liters"],
                    calc["yearly_water_liters"],
                    calc["monthly_cost_usd"],
                    calc["yearly_cost_usd"],
                    "estimated (sample demo)",
                    json.dumps(strategies),
                    now.isoformat(),
                ),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO co2_targets (organisation, target_reduction_pct, baseline_yearly_co2e_kg, note, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (organisation, 35.0, None, "[SAMPLE] Illustrative demo target — replace with your organisation goal.", now.isoformat()),
        )
        conn.commit()
    finally:
        if not db._is_memory:
            conn.close()
    return True
