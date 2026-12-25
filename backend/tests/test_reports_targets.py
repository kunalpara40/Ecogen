"""Tests for CO2 reduction targets and assessments/strategies inclusion in ESG PDF/CSV reports."""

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
                "full_name": "Report User",
                "organisation": "Report Org",
                "email": "report@example.com",
                "password": "password123",
            },
        ).status_code
        == 200
    )
    return client


def test_co2_target_and_reports_include_assessments():
    client = _make_client()

    # Unconfigured target initially
    assert client.get("/api/targets").json()["configured"] is False

    # Set target
    t_resp = client.put("/api/targets", json={"target_reduction_pct": 30.0, "note": "FY2027 AI goal"})
    assert t_resp.status_code == 200
    assert t_resp.json()["configured"] is True
    assert t_resp.json()["target_reduction_pct"] == 30.0

    # Create a chat request (for savings progress) and an assessment (for report section)
    assert client.post("/api/chat", json={"prompt": "Explain photosynthesis in simple terms"}).status_code == 200
    assert (
        client.post(
            "/api/assessments",
            json={
                "app_name": "Policy Bot",
                "model_size": "large-flagship",
                "requests_per_day": 200,
                "avg_input_tokens": 400,
                "avg_output_tokens": 300,
            },
        ).status_code
        == 200
    )

    prog = client.get("/api/targets").json()
    assert prog["achieved_reduction_pct"] is not None
    assert prog["progress_pct"] is not None

    csv_resp = client.get("/api/reports/esg?format=csv")
    assert csv_resp.status_code == 200
    assert "Policy Bot" in csv_resp.text
    assert "AI Application Assessments" in csv_resp.text

    pdf_resp = client.get("/api/reports/esg?format=pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")
