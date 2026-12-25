"""Tests for the Sustainability Health Check grading engine and API endpoint."""

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.sustainability.health_check import score_to_grade


def _make_client() -> TestClient:
    settings = Settings(
        database_path=":memory:",
        demo_mode=True,
        ollama_enabled=False,
        grok_api_key="",
        gemini_api_key="",
    )
    client = TestClient(create_app(settings))
    assert (
        client.post(
            "/api/auth/signup",
            json={
                "full_name": "HC User",
                "organisation": "HC Org",
                "email": "hc@example.com",
                "password": "password123",
            },
        ).status_code
        == 200
    )
    return client


def test_score_to_grade_thresholds():
    assert score_to_grade(None) == "N/A"
    assert score_to_grade(94.0) == "A"
    assert score_to_grade(82.0) == "B"
    assert score_to_grade(70.0) == "C"
    assert score_to_grade(58.0) == "D"
    assert score_to_grade(40.0) == "F"


def test_health_check_empty_and_populated():
    client = _make_client()

    # Empty database returns honest N/A grades
    empty = client.get("/api/analytics/health-check")
    assert empty.status_code == 200
    body = empty.json()
    assert body["overall_grade"] == "N/A"
    assert body["overall_score"] is None
    assert set(body["pillars"].keys()) == {
        "energy_efficiency",
        "cost_optimization",
        "renewable_energy",
        "model_selection",
    }

    # Log a simple query (routed to eco-tiny-local -> strong energy/cost/selection scores)
    r = client.post("/api/chat", json={"prompt": "Explain photosynthesis in simple terms"})
    assert r.status_code == 200

    hc = client.get("/api/analytics/health-check")
    assert hc.status_code == 200
    data = hc.json()
    assert data["evaluated_requests"] == 1
    assert data["overall_grade"] in {"A", "B", "C", "D", "F"}
    assert 0.0 <= data["overall_score"] <= 100.0
    assert data["pillars"]["energy_efficiency"]["score"] > 80.0
    assert data["pillars"]["model_selection"]["score"] == 100.0
    assert data["pillars"]["renewable_energy"]["status"] == "estimated (proxy)"
