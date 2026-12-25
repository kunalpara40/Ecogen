"""Tests for AI Application Footprint Assessment & comparison."""

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


def _make_client() -> TestClient:
    client = TestClient(
        create_app(
            Settings(
                database_path=":memory:",
                demo_mode=True,
                ollama_enabled=False,
                grok_api_key="",
                gemini_api_key="",
                electricity_maps_api_key="",
            )
        )
    )
    assert (
        client.post(
            "/api/auth/signup",
            json={
                "full_name": "Assess User",
                "organisation": "Assess Org",
                "email": "assess@example.com",
                "password": "password123",
            },
        ).status_code
        == 200
    )
    return client


def test_create_list_compare_delete_assessments():
    client = _make_client()

    a_resp = client.post(
        "/api/assessments",
        json={
            "app_name": "Claims Assistant",
            "organisation": "Allianz",
            "model_size": "large-flagship",
            "requests_per_day": 1000,
            "avg_input_tokens": 500,
            "avg_output_tokens": 400,
        },
    )
    assert a_resp.status_code == 200
    a = a_resp.json()
    assert a["is_estimated"] is True
    assert a["monthly_energy_kwh"] > 0
    assert a["yearly_energy_kwh"] > a["monthly_energy_kwh"]
    assert a["yearly_co2e_kg"] > 0
    assert a["yearly_cost_usd"] > 0
    strategy_ids = {s["strategy_id"] for s in a["strategies"]}
    assert {"smaller_model", "shorter_prompts", "limit_output", "caching", "lower_carbon_region"}.issubset(
        strategy_ids
    )
    for strat in a["strategies"]:
        assert strat["label"] == "estimated"
        assert strat["baseline_yearly_co2e_kg"] == a["yearly_co2e_kg"]
        assert strat["estimated_yearly_co2e_saved_kg"] > 0
        assert strat["assumption"]

    b_resp = client.post(
        "/api/assessments",
        json={
            "app_name": "Claims Assistant (Compact)",
            "organisation": "Allianz",
            "model_size": "efficient-small",
            "requests_per_day": 1000,
            "avg_input_tokens": 500,
            "avg_output_tokens": 400,
        },
    )
    assert b_resp.status_code == 200
    b = b_resp.json()
    assert b["yearly_co2e_kg"] < a["yearly_co2e_kg"]

    # List
    lst = client.get("/api/assessments").json()
    assert lst["count"] == 2

    # Compare (A is baseline)
    cmp_resp = client.get(f"/api/assessments/compare?id_a={a['assessment_id']}&id_b={b['assessment_id']}")
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()["comparison"]
    assert cmp_data["baseline_assessment_id"] == a["assessment_id"]
    assert cmp_data["yearly_co2e_reduction_pct"] > 50.0
    assert cmp_data["yearly_cost_reduction_pct"] > 80.0

    # Delete
    del_resp = client.delete(f"/api/assessments/{b['assessment_id']}")
    assert del_resp.status_code == 200
    assert client.get("/api/assessments").json()["count"] == 1
