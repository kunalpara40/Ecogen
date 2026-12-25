"""Analytics, model comparison, methodology, and request log endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from backend.api.auth import require_current_user
from backend.sustainability.health_check import compute_health_check
from backend.sustainability.methodology import build_methodology_summary

router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/analytics/summary")
async def analytics_summary(
    request: Request,
    start_date: str | None = Query(default=None, description="Inclusive start date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Inclusive end date (YYYY-MM-DD)"),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    state = request.app.state
    org = current_user["organisation"]
    summary = state.repo.get_summary(start_date=start_date, end_date=end_date, organisation=org)
    summary["organisation"] = org
    summary["period"] = {"start_date": start_date, "end_date": end_date}
    summary["baseline_model"] = state.model_manager.get_baseline_profile().model_id
    summary["metric_label"] = "estimated"
    summary["methodology_version"] = build_methodology_summary(state.settings)["methodology_version"]
    return summary


@router.get("/analytics/models")
async def analytics_models(
    request: Request,
    start_date: str | None = Query(default=None, description="Inclusive start date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Inclusive end date (YYYY-MM-DD)"),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    state = request.app.state
    org = current_user["organisation"]
    models = state.repo.get_model_breakdown(start_date=start_date, end_date=end_date, organisation=org)
    return {
        "organisation": org,
        "period": {"start_date": start_date, "end_date": end_date},
        "models": models,
        "metric_label": "estimated",
    }


@router.get("/requests")
async def list_requests(
    request: Request,
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    model: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    org = current_user["organisation"]
    records = request.app.state.repo.list_requests(
        start_date=start_date,
        end_date=end_date,
        model=model,
        status=status,
        limit=limit,
        organisation=org,
    )
    return {"organisation": org, "count": len(records), "records": records}


@router.get("/models")
async def list_models(request: Request) -> dict[str, Any]:
    state = request.app.state
    return {
        "demo_mode": state.settings.demo_mode,
        "baseline_model_id": state.model_manager.get_baseline_profile().model_id,
        "default_routing_policy": state.settings.default_routing_policy,
        "models": state.model_manager.list_public_profiles(),
    }


@router.get("/methodology")
async def get_methodology(request: Request) -> dict[str, Any]:
    return build_methodology_summary(request.app.state.settings)


@router.get("/analytics/health-check")
async def analytics_health_check(
    request: Request,
    start_date: str | None = Query(default=None, description="Inclusive start date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Inclusive end date (YYYY-MM-DD)"),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    state = request.app.state
    org = current_user["organisation"]
    summary = state.repo.get_summary(start_date=start_date, end_date=end_date, organisation=org)
    records = state.repo.list_requests(start_date=start_date, end_date=end_date, limit=1000, organisation=org)
    result = compute_health_check(
        summary=summary,
        requests=records,
        model_manager=state.model_manager,
        settings=state.settings,
    )
    result["organisation"] = org
    result["period"] = {"start_date": start_date, "end_date": end_date}
    return result


class CO2TargetRequest(BaseModel):
    target_reduction_pct: float = Field(..., gt=0.0, le=95.0, description="Target CO2e reduction % vs baseline")
    baseline_yearly_co2e_kg: float | None = Field(default=None, ge=0.0)
    note: str | None = Field(default=None, max_length=300)


def compute_target_progress(db, repo, org: str) -> dict[str, Any]:
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM co2_targets WHERE organisation = ?", (org,)).fetchone()
    finally:
        if not db._is_memory:
            conn.close()

    summary = repo.get_summary(organisation=org)
    achieved_pct = summary.get("carbon_saved_pct")

    if not row:
        return {
            "organisation": org,
            "configured": False,
            "target_reduction_pct": None,
            "achieved_reduction_pct": achieved_pct,
            "progress_pct": None,
            "status": "not_configured",
            "baseline_note": "No CO2 reduction target set for this organisation yet.",
        }

    target_pct = float(row["target_reduction_pct"])
    progress = (
        round(min(100.0, max(0.0, (float(achieved_pct) / target_pct) * 100.0)), 1)
        if achieved_pct is not None and target_pct > 0
        else None
    )
    status = "no_data"
    if achieved_pct is not None:
        status = "on_track" if achieved_pct >= target_pct else "in_progress"

    return {
        "organisation": org,
        "configured": True,
        "target_reduction_pct": target_pct,
        "baseline_yearly_co2e_kg": row["baseline_yearly_co2e_kg"],
        "achieved_reduction_pct": achieved_pct,
        "progress_pct": progress,
        "status": status,
        "note": row["note"],
        "updated_at": row["updated_at"],
        "label": "estimated vs baseline model",
    }


@router.get("/targets")
async def get_co2_target(
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    state = request.app.state
    return compute_target_progress(state.db, state.repo, current_user["organisation"])


@router.put("/targets")
async def set_co2_target(
    payload: CO2TargetRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    state = request.app.state
    db = state.db
    org = current_user["organisation"]
    updated_at = datetime.now(timezone.utc).isoformat()
    conn = db.connect()
    try:
        conn.execute(
            """
            INSERT INTO co2_targets (organisation, target_reduction_pct, baseline_yearly_co2e_kg, note, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(organisation) DO UPDATE SET
                target_reduction_pct = excluded.target_reduction_pct,
                baseline_yearly_co2e_kg = excluded.baseline_yearly_co2e_kg,
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (org, payload.target_reduction_pct, payload.baseline_yearly_co2e_kg, payload.note, updated_at),
        )
        conn.commit()
    finally:
        if not db._is_memory:
            conn.close()
    return compute_target_progress(db, state.repo, org)
