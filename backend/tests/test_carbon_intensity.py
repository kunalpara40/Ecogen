"""Comprehensive tests for Regional Carbon Intensity Map service, API, caching, and chat integration."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.connection import Database
from backend.main import create_app
from backend.sustainability.carbon_intensity import (
    CarbonIntensityService,
    calculate_emissions,
    classify_intensity,
)


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def _make_client(**overrides) -> TestClient:
    defaults = {
        "database_path": ":memory:",
        "demo_mode": True,
        "ollama_enabled": False,
        "grok_api_key": "",
        "gemini_api_key": "",
        "electricity_maps_api_key": "",
        "google_maps_api_key": "",
    }
    defaults.update(overrides)
    client = TestClient(create_app(Settings(**defaults)))
    assert client.post("/api/auth/demo").status_code == 200
    return client


def test_classify_intensity_and_emissions_formula():
    assert classify_intensity(None) == "unavailable"
    assert classify_intensity(55.0) == "low"
    assert classify_intensity(220.0) == "medium"
    assert classify_intensity(480.0) == "high"

    calc = calculate_emissions(0.05, 400.0)
    assert calc["co2e_grams"] == 20.0
    assert calc["co2e_kg"] == 0.02

    with pytest.raises(ValueError):
        calculate_emissions(-1.0, 200.0)


def test_regions_and_unsupported_zone():
    client = _make_client()
    r = client.get("/api/carbon-intensity/regions")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] >= 10
    zones = [x["zone"] for x in body["regions"]]
    assert "DE" in zones and "FR" in zones and "IN-NO" in zones

    bad = client.get("/api/carbon-intensity/region/INVALID-ZONE")
    assert bad.status_code == 404


def test_missing_api_key_returns_unavailable_not_fake_data():
    client = _make_client(electricity_maps_api_key="")
    r = client.get("/api/carbon-intensity/region/DE")
    assert r.status_code == 200
    body = r.json()
    assert body["carbon_intensity_gco2_kwh"] is None
    assert body["status"] == "unavailable"
    assert body["is_live"] is False
    assert body["level"] == "unavailable"

    est = client.get("/api/carbon-intensity/estimate?zone=DE&energy_kwh=0.05")
    assert est.status_code == 200
    assert est.json()["co2e_grams"] is None
    assert est.json()["status"] == "unavailable"


def test_electricity_maps_live_fetch_caching_and_stale_fallback():
    db = Database(":memory:")
    settings = Settings(
        database_path=":memory:",
        electricity_maps_api_key="server-secret-token",
        carbon_intensity_cache_ttl_seconds=900,
    )
    calls = {"count": 0, "mode": "ok"}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        assert request.headers.get("auth-token") == "server-secret-token"
        zone = request.url.params.get("zone")
        if calls["mode"] == "timeout":
            raise httpx.ReadTimeout("timed out")
        if calls["mode"] == "429":
            return httpx.Response(429, json={"error": "rate limit"})
        intensity = 45.0 if zone == "FR" else 380.0
        return httpx.Response(
            200,
            json={
                "zone": zone,
                "carbonIntensity": intensity,
                "datetime": "2026-12-25T10:00:00.000Z",
                "isEstimated": False,
            },
        )

    service = CarbonIntensityService(settings, db, transport=_mock_transport(handler))

    # 1. Live fetch populates cache
    fr = asyncio.run(service.get_region_intensity("FR"))
    assert fr["carbon_intensity_gco2_kwh"] == 45.0
    assert fr["status"] == "live"
    assert fr["is_live"] is True
    assert fr["level"] == "low"
    assert calls["count"] == 1

    # 2. Second fetch hits cache (no extra API call)
    fr2 = asyncio.run(service.get_region_intensity("FR"))
    assert fr2["cached"] is True
    assert calls["count"] == 1

    # 3. Force refresh with timeout falls back transparently to stale cache
    calls["mode"] = "timeout"
    fr_stale = asyncio.run(service.get_region_intensity("FR", force_refresh=True))
    assert fr_stale["carbon_intensity_gco2_kwh"] == 45.0
    assert fr_stale["status"] == "stale_cache"
    assert fr_stale["stale"] is True
    assert fr_stale["is_live"] is False

    # 4. Uncached zone hitting 429 returns rate_limited honestly
    calls["mode"] = "429"
    de_rl = asyncio.run(service.get_region_intensity("DE"))
    assert de_rl["carbon_intensity_gco2_kwh"] is None
    assert de_rl["status"] == "rate_limited"

    # 5. Comparison works using mocked live data
    calls["mode"] = "ok"
    comp = asyncio.run(service.compare_regions(["FR", "DE"], energy_kwh=0.1))
    assert comp["comparison_summary"]["lowest_zone"] == "FR"
    assert comp["comparison_summary"]["highest_zone"] == "DE"
    assert comp["comparison_summary"]["intensity_difference_gco2_kwh"] == 335.0
    assert comp["comparison_summary"]["estimated_emissions_difference_grams"] == 33.5


def test_map_endpoint_never_leaks_electricity_maps_secret():
    secret = "super-secret-em-token-12345"
    client = _make_client(electricity_maps_api_key=secret, google_maps_api_key="browser-key-abc")
    r = client.get("/api/carbon-intensity/map")
    assert r.status_code == 200
    raw = json.dumps(r.json())
    assert secret not in raw
    assert r.json()["summary"]["electricity_maps_configured"] is True
    assert r.json()["summary"]["google_maps_configured"] is True


def test_chat_persists_scenario_region_and_uses_regional_factor():
    client = _make_client(electricity_maps_api_key="fake-em-key")
    db = client.app.state.db
    settings = client.app.state.settings

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "zone": "FR",
                "carbonIntensity": 50.0,
                "datetime": "2026-12-25T10:00:00.000Z",
                "isEstimated": False,
            },
        )

    client.app.state.carbon_intensity_service = CarbonIntensityService(
        settings, db, transport=_mock_transport(handler)
    )

    resp = client.post(
        "/api/chat",
        json={"prompt": "Explain photosynthesis in simple terms", "execution_region": "FR"},
    )
    assert resp.status_code == 200
    data = resp.json()
    m = data["metrics"]
    assert m["execution_region"] == "FR"
    assert m["region_label_type"] == "scenario_estimation"
    assert m["carbon_intensity_gco2_kwh"] == 50.0
    expected_kg = round(m["energy_kwh"] * 0.05, 8)
    assert m["carbon_kg_co2e"] == expected_kg

    # Confirm persisted in SQLite
    rows = client.app.state.repo.list_requests(limit=5)
    assert rows[0]["execution_region"] == "FR"
    assert rows[0]["carbon_intensity_gco2_kwh"] == 50.0
    assert rows[0]["region_label_type"] == "scenario_estimation"

    # Unsupported execution_region rejected cleanly
    bad = client.post("/api/chat", json={"prompt": "Hello", "execution_region": "NOPE"})
    assert bad.status_code == 400
