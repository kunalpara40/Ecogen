"""Tests for organisation-level data isolation and auth enforcement on data APIs."""

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


def _make_app():
    return create_app(
        Settings(
            database_path=":memory:",
            demo_mode=True,
            ollama_enabled=False,
            grok_api_key="",
            gemini_api_key="",
            electricity_maps_api_key="",
        )
    )


def test_data_apis_require_authentication():
    client = TestClient(_make_app())
    assert client.get("/api/analytics/summary").status_code == 401
    assert client.get("/api/analytics/models").status_code == 401
    assert client.get("/api/analytics/health-check").status_code == 401
    assert client.get("/api/requests").status_code == 401
    assert client.get("/api/reports/esg?format=pdf").status_code == 401
    assert client.get("/api/assessments").status_code == 401
    assert client.post("/api/chat", json={"prompt": "Hello"}).status_code == 401
    assert (
        client.post(
            "/api/import/csv",
            files={"file": ("test.csv", b"app_name,model_size,input_tokens,output_tokens\nA,edge-tiny,10,10\n", "text/csv")},
        ).status_code
        == 401
    )


def test_organisations_cannot_see_each_others_data():
    app = _make_app()
    allianz = TestClient(app)
    acme = TestClient(app)

    assert (
        allianz.post(
            "/api/auth/signup",
            json={
                "full_name": "Allianz User",
                "organisation": "Allianz",
                "email": "user@allianz.example",
                "password": "password123",
            },
        ).status_code
        == 200
    )
    assert (
        acme.post(
            "/api/auth/signup",
            json={
                "full_name": "Acme User",
                "organisation": "Acme Insurance",
                "email": "user@acme.example",
                "password": "password123",
            },
        ).status_code
        == 200
    )

    # Allianz creates 1 chat request and 1 assessment
    assert allianz.post("/api/chat", json={"prompt": "Explain photosynthesis in simple terms"}).status_code == 200
    asmt_a = allianz.post(
        "/api/assessments",
        json={
            "app_name": "Allianz Claims AI",
            "model_size": "balanced-medium",
            "requests_per_day": 500,
            "avg_input_tokens": 300,
            "avg_output_tokens": 200,
        },
    ).json()

    # Acme sees 0 requests, 0 assessments, and gets 404 when querying Allianz's assessment
    assert acme.get("/api/analytics/summary").json()["total_requests"] == 0
    assert acme.get("/api/assessments").json()["count"] == 0
    assert acme.get(f"/api/assessments/{asmt_a['assessment_id']}").status_code == 404

    # Allianz sees its own data
    assert allianz.get("/api/analytics/summary").json()["total_requests"] == 1
    assert allianz.get("/api/assessments").json()["count"] == 1
