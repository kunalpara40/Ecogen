"""API endpoints for assessing, saving, comparing, and deleting AI Application footprints."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from backend.api.auth import require_current_user

from backend.sustainability.assessments import (
    MODEL_SIZE_TIERS,
    calculate_application_footprint,
    compare_assessments,
    recommend_strategies,
)

router = APIRouter(prefix="/api/assessments", tags=["assessments"])


class AssessmentCreateRequest(BaseModel):
    app_name: str = Field(..., min_length=2, max_length=120)
    organisation: str = Field(default="Allianz", min_length=2, max_length=120)
    model_size: str = Field(..., description="edge-tiny | efficient-small | balanced-medium | large-flagship")
    requests_per_day: int = Field(..., gt=0, le=100_000_000)
    avg_input_tokens: int = Field(..., ge=0, le=200_000)
    avg_output_tokens: int = Field(..., ge=0, le=200_000)
    region: str | None = Field(default=None, max_length=32, description="Optional Electricity Maps zone code")


def _row_to_dict(row) -> dict[str, Any]:
    d = dict(row)
    raw_strats = d.pop("strategies_json", None)
    d["strategies"] = json.loads(raw_strats) if raw_strats else []
    d["is_estimated"] = True
    return d


@router.get("/tiers")
async def list_model_size_tiers() -> dict[str, Any]:
    return {"tiers": MODEL_SIZE_TIERS}


@router.post("")
async def create_assessment(
    payload: AssessmentCreateRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    state = request.app.state
    settings = state.settings
    carbon_service = state.carbon_intensity_service
    db = state.db
    org = current_user["organisation"]

    region_code = (payload.region or "").strip().upper() or None
    ci_gco2 = round(settings.grid_carbon_intensity_kg_per_kwh * 1000.0, 2)
    ci_source = f"Global-average assumption ({settings.grid_carbon_intensity_source})"

    if region_code:
        try:
            reg = await carbon_service.get_region_intensity(region_code)
            if reg["carbon_intensity_gco2_kwh"] is not None:
                ci_gco2 = reg["carbon_intensity_gco2_kwh"]
                ci_source = reg["source"]
            else:
                ci_source = f"Global-average fallback ({reg['source']})"
        except KeyError:
            raise HTTPException(status_code=400, detail=f"Unsupported region '{region_code}'.")

    try:
        calc = calculate_application_footprint(
            model_size=payload.model_size,
            requests_per_day=payload.requests_per_day,
            avg_input_tokens=payload.avg_input_tokens,
            avg_output_tokens=payload.avg_output_tokens,
            carbon_intensity_gco2_kwh=ci_gco2,
            carbon_intensity_source=ci_source,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    assessment_id = f"asmt_{uuid.uuid4().hex[:10]}"
    created_at = datetime.now(timezone.utc).isoformat()
    strategies = recommend_strategies(
        model_size=payload.model_size,
        requests_per_day=payload.requests_per_day,
        avg_input_tokens=payload.avg_input_tokens,
        avg_output_tokens=payload.avg_output_tokens,
        carbon_intensity_gco2_kwh=ci_gco2,
        carbon_intensity_source=ci_source,
        baseline_footprint=calc,
        settings=settings,
    )

    conn = db.connect()
    try:
        conn.execute(
            """
            INSERT INTO app_assessments (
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
                assessment_id,
                org,
                payload.app_name.strip(),
                payload.model_size,
                payload.requests_per_day,
                payload.avg_input_tokens,
                payload.avg_output_tokens,
                region_code,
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
                calc["data_quality"],
                json.dumps(strategies),
                created_at,
            ),
        )
        conn.commit()
    finally:
        if not db._is_memory:
            conn.close()

    return {
        "assessment_id": assessment_id,
        "organisation": org,
        "app_name": payload.app_name.strip(),
        "model_size": payload.model_size,
        "requests_per_day": payload.requests_per_day,
        "avg_input_tokens": payload.avg_input_tokens,
        "avg_output_tokens": payload.avg_output_tokens,
        "region": region_code,
        **calc,
        "strategies": strategies,
        "is_estimated": True,
        "created_at": created_at,
    }


@router.get("")
async def list_assessments(
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    db = request.app.state.db
    org = current_user["organisation"]
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM app_assessments WHERE organisation = ? ORDER BY created_at DESC",
            (org,),
        ).fetchall()
        items = [_row_to_dict(r) for r in rows]
    finally:
        if not db._is_memory:
            conn.close()
    return {"organisation": org, "count": len(items), "assessments": items}


@router.get("/compare")
async def compare_two_assessments(
    request: Request,
    id_a: str = Query(..., description="Baseline assessment ID"),
    id_b: str = Query(..., description="Comparison assessment ID"),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    db = request.app.state.db
    org = current_user["organisation"]
    conn = db.connect()
    try:
        row_a = conn.execute(
            "SELECT * FROM app_assessments WHERE assessment_id = ? AND organisation = ?",
            (id_a, org),
        ).fetchone()
        row_b = conn.execute(
            "SELECT * FROM app_assessments WHERE assessment_id = ? AND organisation = ?",
            (id_b, org),
        ).fetchone()
    finally:
        if not db._is_memory:
            conn.close()
    if not row_a or not row_b:
        raise HTTPException(status_code=404, detail="One or both assessment IDs were not found.")
    a = _row_to_dict(row_a)
    b = _row_to_dict(row_b)
    return {"baseline": a, "compared": b, "comparison": compare_assessments(a, b)}


@router.get("/{assessment_id}")
async def get_assessment(
    assessment_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    db = request.app.state.db
    org = current_user["organisation"]
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM app_assessments WHERE assessment_id = ? AND organisation = ?",
            (assessment_id, org),
        ).fetchone()
    finally:
        if not db._is_memory:
            conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    return _row_to_dict(row)


@router.delete("/{assessment_id}")
async def delete_assessment(
    assessment_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, str]:
    db = request.app.state.db
    org = current_user["organisation"]
    conn = db.connect()
    try:
        cur = conn.execute(
            "DELETE FROM app_assessments WHERE assessment_id = ? AND organisation = ?",
            (assessment_id, org),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Assessment not found.")
    finally:
        if not db._is_memory:
            conn.close()
    return {"status": "deleted", "assessment_id": assessment_id}
