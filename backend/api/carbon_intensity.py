"""FastAPI endpoints for the Regional Carbon Intensity Map feature."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from backend.sustainability.carbon_intensity import calculate_emissions

router = APIRouter(prefix="/api/carbon-intensity", tags=["carbon-intensity"])

# Lightweight in-memory per-IP rate limiter for carbon-intensity endpoints (60 req / min).
_RATE_LIMIT_WINDOW_S = 60.0
_RATE_LIMIT_MAX_REQUESTS = 60
_ip_hits: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    q = _ip_hits[client_ip]
    cutoff = now - _RATE_LIMIT_WINDOW_S
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= _RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for carbon-intensity endpoints. Please retry shortly.",
        )
    q.append(now)


@router.get("/regions")
async def list_supported_regions(request: Request) -> dict[str, Any]:
    _check_rate_limit(request)
    service = request.app.state.carbon_intensity_service
    settings = request.app.state.settings
    regions = service.list_regions()
    return {
        "count": len(regions),
        "default_execution_region": settings.default_execution_region or None,
        "electricity_maps_configured": bool(settings.electricity_maps_api_key),
        "google_maps_configured": bool(settings.google_maps_api_key),
        "regions": regions,
    }


@router.get("/region/{zone}")
async def get_region_carbon_intensity(
    zone: str,
    request: Request,
    refresh: bool = Query(default=False, description="Force refresh bypassing cache"),
) -> dict[str, Any]:
    _check_rate_limit(request)
    service = request.app.state.carbon_intensity_service
    try:
        return await service.get_region_intensity(zone, force_refresh=refresh)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc


@router.get("/map")
async def get_map_carbon_intensity(request: Request) -> dict[str, Any]:
    _check_rate_limit(request)
    service = request.app.state.carbon_intensity_service
    return await service.get_map_data()


@router.get("/estimate")
async def estimate_workload_emissions(
    request: Request,
    zone: str = Query(..., min_length=2, max_length=32, description="Supported Electricity Maps grid zone"),
    energy_kwh: float = Query(..., ge=0.0, le=1_000_000.0, description="AI workload energy consumption in kWh"),
    compare_zone: str | None = Query(default=None, max_length=32, description="Optional second grid zone for comparison"),
) -> dict[str, Any]:
    _check_rate_limit(request)
    service = request.app.state.carbon_intensity_service
    try:
        region_data = await service.get_region_intensity(zone)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc

    ci_val = region_data["carbon_intensity_gco2_kwh"]
    if ci_val is not None:
        calc = calculate_emissions(energy_kwh, ci_val)
        co2e_grams = calc["co2e_grams"]
        co2e_kg = calc["co2e_kg"]
        status = "estimated"
        source = region_data["source"]
    else:
        co2e_grams = None
        co2e_kg = None
        status = "unavailable"
        source = region_data["source"]

    result: dict[str, Any] = {
        "zone": region_data["zone"],
        "region_name": region_data["name"],
        "energy_kwh": energy_kwh,
        "carbon_intensity_gco2_kwh": ci_val,
        "units": "gCO2e/kWh",
        "co2e_grams": co2e_grams,
        "co2e_kg": co2e_kg,
        "formula": "CO2e (grams) = Energy (kWh) * Carbon Intensity (gCO2e/kWh)",
        "level": region_data["level"],
        "status": status,
        "source": source,
        "is_live": region_data["is_live"],
        "stale": region_data["stale"],
        "data_timestamp": region_data["data_timestamp"],
        "error_message": region_data["error_message"],
        "scenario_note": (
            "Estimation scenario only — does not assume the selected region is the physical "
            "data-center location of a hosted AI model."
        ),
    }

    if compare_zone:
        try:
            comp = await service.compare_regions([zone, compare_zone], energy_kwh)
            result["comparison"] = comp
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc

    return result


@router.get("/compare")
async def compare_carbon_regions(
    request: Request,
    zones: str = Query(..., description="Comma-separated grid zones, e.g. DE,FR,IN-NO"),
    energy_kwh: float = Query(default=0.01, ge=0.0, le=1_000_000.0, description="AI workload energy in kWh"),
) -> dict[str, Any]:
    _check_rate_limit(request)
    zone_list = [z.strip() for z in zones.split(",") if z.strip()]
    service = request.app.state.carbon_intensity_service
    try:
        return await service.compare_regions(zone_list, energy_kwh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
