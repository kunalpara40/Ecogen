"""CSV usage import endpoint for measuring external AI application logs."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from backend.api.auth import require_current_user
from backend.config import PROJECT_ROOT
from backend.sustainability.assessments import MODEL_SIZE_TIERS
from backend.sustainability.estimator import estimate_impact
from backend.sustainability.methodology import PROVENANCE_ESTIMATED

router = APIRouter(prefix="/api/import", tags=["import"])
SAMPLE_CSV_PATH = PROJECT_ROOT / "sample_data" / "ai_usage_sample.csv"


@router.get("/sample")
async def download_sample_csv() -> FileResponse:
    if not SAMPLE_CSV_PATH.is_file():
        raise HTTPException(status_code=404, detail="Sample CSV file not found.")
    return FileResponse(
        str(SAMPLE_CSV_PATH),
        media_type="text/csv; charset=utf-8",
        filename="ai_usage_sample.csv",
    )


@router.post("/csv")
async def import_usage_csv(
    request: Request,
    file: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a valid .csv file.")

    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV file exceeds 5 MB limit.")

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV file must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text))
    required_cols = {"app_name", "model_size", "input_tokens", "output_tokens"}
    if not reader.fieldnames or not required_cols.issubset({c.strip() for c in reader.fieldnames if c}):
        raise HTTPException(
            status_code=400,
            detail=f"CSV must contain header columns: {', '.join(sorted(required_cols))}.",
        )

    state = request.app.state
    settings = state.settings
    repo = state.repo
    carbon_service = state.carbon_intensity_service
    baseline_profile = state.model_manager.get_baseline_profile()

    imported = 0
    skipped = 0
    errors: list[str] = []
    total_energy = 0.0
    total_carbon = 0.0

    for line_num, row in enumerate(reader, start=2):
        try:
            app_name = (row.get("app_name") or "").strip()
            model_size = (row.get("model_size") or "").strip()
            if not app_name or model_size not in MODEL_SIZE_TIERS:
                raise ValueError(f"Invalid app_name or model_size '{model_size}'.")
            in_tok = int(row["input_tokens"])
            out_tok = int(row["output_tokens"])
            if in_tok < 0 or out_tok < 0:
                raise ValueError("Token counts must be non-negative.")

            provider = (row.get("provider") or "csv-import").strip()
            region = (row.get("region") or "").strip().upper() or None
            ts = (row.get("timestamp") or datetime.now(timezone.utc).isoformat()).strip()
            task_cat = (row.get("task_category") or "general_qa").strip()
            complexity = (row.get("complexity") or "medium").strip().lower()
            if complexity not in {"low", "medium", "high"}:
                complexity = "medium"

            ci_override_kg: float | None = None
            ci_gco2 = round(settings.grid_carbon_intensity_kg_per_kwh * 1000.0, 2)
            ci_source = f"Global-average assumption ({settings.grid_carbon_intensity_source})"
            region_label = "global_default"

            if region:
                try:
                    reg = await carbon_service.get_region_intensity(region)
                    if reg["carbon_intensity_gco2_kwh"] is not None:
                        ci_gco2 = reg["carbon_intensity_gco2_kwh"]
                        ci_override_kg = ci_gco2 / 1000.0
                        ci_source = reg["source"]
                        region_label = "scenario_estimation"
                    else:
                        region_label = "scenario_fallback_global_default"
                        ci_source = f"Global-average fallback ({reg['source']})"
                except KeyError:
                    region_label = "unknown_region_global_default"

            tier_info = MODEL_SIZE_TIERS[model_size]
            est = estimate_impact(
                input_tokens=in_tok,
                output_tokens=out_tok,
                energy_tier=model_size,
                cost_in_per_1k_usd=tier_info["cost_in_per_1k_usd"],
                cost_out_per_1k_usd=tier_info["cost_out_per_1k_usd"],
                token_source=PROVENANCE_ESTIMATED,
                settings=settings,
                is_simulated=False,
                carbon_intensity_kg_per_kwh_override=ci_override_kg,
            )
            base_est = estimate_impact(
                input_tokens=in_tok,
                output_tokens=out_tok,
                energy_tier=baseline_profile.energy_tier,
                cost_in_per_1k_usd=baseline_profile.cost_in_per_1k_usd,
                cost_out_per_1k_usd=baseline_profile.cost_out_per_1k_usd,
                token_source=PROVENANCE_ESTIMATED,
                settings=settings,
                is_simulated=False,
                carbon_intensity_kg_per_kwh_override=ci_override_kg,
            )

            req_id = f"csv_{uuid.uuid4().hex[:10]}"
            record = {
                "request_id": req_id,
                "session_id": f"csv:{app_name[:40]}",
                "timestamp": ts,
                "prompt_ref": f"[CSV import: {app_name}]",
                "prompt_storage_mode": "metadata_only",
                "prompt_chars": 0,
                "task_category": task_cat,
                "complexity": complexity,
                "routing_policy": "csv_import",
                "selected_model": model_size,
                "provider": provider,
                "routing_reason": f"Imported from CSV for application '{app_name}'.",
                "routing_metadata": {"source_file": file.filename, "app_name": app_name},
                "fallback_used": False,
                "router_overhead_ms": 0.0,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "token_source": PROVENANCE_ESTIMATED,
                "latency_ms": None,
                "status": "success",
                "error_message": None,
                "energy_kwh": est.energy_kwh,
                "carbon_kg_co2e": est.carbon_kg_co2e,
                "water_liters": est.water_liters,
                "estimated_cost_usd": est.estimated_cost_usd,
                "baseline_model": baseline_profile.model_id,
                "baseline_energy_kwh": base_est.energy_kwh,
                "baseline_carbon_kg_co2e": base_est.carbon_kg_co2e,
                "baseline_water_liters": base_est.water_liters,
                "metric_source": "estimated:csv_import",
                "calculation_method": est.calculation_method,
                "methodology_version": est.methodology_version,
                "data_quality": "estimated (CSV import)",
                "is_simulated": False,
                "execution_region": region,
                "region_label_type": region_label,
                "carbon_intensity_gco2_kwh": ci_gco2,
                "carbon_intensity_source": ci_source,
                "organisation": current_user["organisation"],
            }
            repo.save_request(record)
            imported += 1
            total_energy += est.energy_kwh or 0.0
            total_carbon += est.carbon_kg_co2e or 0.0
        except Exception as exc:
            skipped += 1
            if len(errors) < 10:
                errors.append(f"Row {line_num}: {exc}")

    return {
        "filename": file.filename,
        "imported": imported,
        "skipped": skipped,
        "errors": errors,
        "total_energy_kwh": round(total_energy, 8),
        "total_carbon_kg_co2e": round(total_carbon, 8),
        "label": "estimated (CSV import)",
    }
