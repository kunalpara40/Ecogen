"""Tests for external AI usage CSV import and sample file download."""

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
                "full_name": "CSV User",
                "organisation": "CSV Org",
                "email": "csv@example.com",
                "password": "password123",
            },
        ).status_code
        == 200
    )
    return client


def test_sample_csv_download_and_import():
    client = _make_client()

    sample = client.get("/api/import/sample")
    assert sample.status_code == 200
    assert "app_name" in sample.text

    upload = client.post(
        "/api/import/csv",
        files={"file": ("ai_usage_sample.csv", sample.content, "text/csv")},
    )
    assert upload.status_code == 200
    body = upload.json()
    assert body["imported"] == 5
    assert body["skipped"] == 0
    assert body["total_energy_kwh"] > 0
    assert body["total_carbon_kg_co2e"] > 0
    assert "estimated" in body["label"]

    # Confirm imported rows appear in analytics summary
    summary = client.get("/api/analytics/summary").json()
    assert summary["total_requests"] == 5


def test_csv_import_handles_invalid_rows_and_headers():
    client = _make_client()

    bad_headers = client.post(
        "/api/import/csv",
        files={"file": ("bad.csv", b"foo,bar\n1,2\n", "text/csv")},
    )
    assert bad_headers.status_code == 400

    mixed = b"app_name,model_size,input_tokens,output_tokens\nGoodApp,edge-tiny,100,50\nBadApp,unknown-tier,100,50\n"
    res = client.post(
        "/api/import/csv",
        files={"file": ("mixed.csv", mixed, "text/csv")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["imported"] == 1
    assert data["skipped"] == 1
    assert len(data["errors"]) == 1
