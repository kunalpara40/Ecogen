"""Analytics, model comparison, methodology, and request log endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from backend.sustainability.health_check import compute_health_check
from backend.sustainability.methodology import build_methodology_summary

router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/analytics/summary")
async def analytics_summary(
    request: Request,
    start_date: str | None = Query(default=None, description="Inclusive start date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Inclusive end date (YYYY-MM-DD)"),
) -> dict[str, Any]:
    state = request.app.state
    summary = state.repo.get_summary(start_date=start_date, end_date=end_date)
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
) -> dict[str, Any]:
    state = request.app.state
    models = state.repo.get_model_breakdown(start_date=start_date, end_date=end_date)
    return {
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
) -> dict[str, Any]:
    records = request.app.state.repo.list_requests(
        start_date=start_date,
        end_date=end_date,
        model=model,
        status=status,
        limit=limit,
    )
    return {"count": len(records), "records": records}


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
) -> dict[str, Any]:
    state = request.app.state
    summary = state.repo.get_summary(start_date=start_date, end_date=end_date)
    records = state.repo.list_requests(start_date=start_date, end_date=end_date, limit=1000)
    result = compute_health_check(
        summary=summary,
        requests=records,
        model_manager=state.model_manager,
        settings=state.settings,
    )
    result["period"] = {"start_date": start_date, "end_date": end_date}
    return result
