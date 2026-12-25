"""End-to-end API tests covering chat, analytics, ESG PDF/CSV reports, and failure handling."""

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


def _make_client(authenticated: bool = True, **overrides) -> TestClient:
    defaults = {
        "database_path": ":memory:",
        "demo_mode": True,
        "ollama_enabled": False,
        "grok_api_key": "",
        "gemini_api_key": "",
    }
    defaults.update(overrides)
    app = create_app(Settings(**defaults))
    client = TestClient(app)
    if authenticated:
        r = client.post(
            "/api/auth/signup",
            json={
                "full_name": "Test User",
                "organisation": "Test Org",
                "email": "test@example.com",
                "password": "password123",
            },
        )
        assert r.status_code == 200
    return client


def test_health_and_frontend_served():
    client = _make_client()
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database_ready"] is True

    home = client.get("/")
    assert home.status_code == 200
    assert "EcoGen Insight" in home.text
    assert "Make AI Smarter." in home.text
    assert "/dashboard" in home.text

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert "Sustainability Overview" in dash.text


def test_end_to_end_chat_analytics_and_reports():
    client = _make_client()

    # Empty period report still succeeds cleanly
    empty_pdf = client.get("/api/reports/esg?format=pdf")
    assert empty_pdf.status_code == 200
    assert empty_pdf.content.startswith(b"%PDF")

    # Submit a simple and a complex prompt
    r1 = client.post("/api/chat", json={"prompt": "Explain photosynthesis in simple terms"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["request_id"].startswith("req_")
    assert d1["selected_model"] == "eco-tiny-local"
    assert d1["metrics"]["energy_kwh"] > 0
    assert "estimated" in d1["metrics"]["data_quality"]

    r2 = client.post(
        "/api/chat",
        json={
            "prompt": (
                "Design a scalable distributed architecture and analyze the trade-offs between "
                "latency, cost, and carbon footprint step-by-step."
            )
        },
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["selected_model"] != "eco-tiny-local"

    # Analytics summary matches stored records
    summary_resp = client.get("/api/analytics/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["total_requests"] == 2
    assert summary["successful_requests"] == 2
    assert summary["failed_requests"] == 0
    assert summary["total_energy_kwh"] > 0
    assert summary["carbon_saved_kg_co2e"] is not None

    # Model breakdown
    models_resp = client.get("/api/analytics/models")
    assert models_resp.status_code == 200
    assert len(models_resp.json()["models"]) >= 1

    # PDF and CSV ESG exports
    pdf_resp = client.get("/api/reports/esg?format=pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    csv_resp = client.get("/api/reports/esg?format=csv")
    assert csv_resp.status_code == 200
    csv_text = csv_resp.text
    assert "request_id" in csv_text
    assert d1["request_id"] in csv_text
    assert d2["request_id"] in csv_text


def test_chat_validation_and_unavailable_provider():
    client = _make_client()
    bad = client.post("/api/chat", json={"prompt": "   "})
    assert bad.status_code == 400

    bad_fmt = client.get("/api/reports/esg?format=xml")
    assert bad_fmt.status_code == 400

    no_models_client = _make_client(
        demo_mode=False,
        ollama_enabled=False,
        grok_api_key="",
        gemini_api_key="",
    )
    resp = no_models_client.post("/api/chat", json={"prompt": "Hello"})
    assert resp.status_code == 503


def test_cross_provider_ai_agent_failover_and_cooldown():
    from backend.models.base import ModelResult

    client = _make_client(
        demo_mode=False,
        ollama_enabled=False,
        grok_api_key="fake-grok-key",
        gemini_api_key="fake-gemini-key",
    )
    manager = client.app.state.model_manager
    router = client.app.state.router

    called_models = []

    async def fake_invoke(model_id: str, prompt: str) -> ModelResult:
        called_models.append(model_id)
        if model_id.startswith("gemini"):
            return ModelResult(
                answer=None,
                model_id=model_id,
                provider="gemini",
                input_tokens=None,
                output_tokens=None,
                latency_ms=120.0,
                status="error",
                token_source="unavailable",
                error_message="Gemini HTTP 503 high demand",
            )
        return ModelResult(
            answer="Hello from Grok failover!",
            model_id=model_id,
            provider="grok",
            input_tokens=10,
            output_tokens=8,
            latency_ms=250.0,
            status="success",
            token_source="provider_reported",
        )

    manager.invoke = fake_invoke

    r1 = client.post("/api/chat", json={"prompt": "Explain photosynthesis in simple terms"})
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["provider"] == "grok"
    assert body1["fallback_used"] is True
    assert body1["answer"] == "Hello from Grok failover!"
    assert "Agent failover triggered" in body1["routing_reason"]
    assert router.is_in_cooldown("gemini-flash") is True
    # First fallback after gemini MUST be grok (cross-provider priority)
    assert called_models[0].startswith("gemini")
    assert called_models[1].startswith("grok")

    # On the very next prompt, overloaded gemini-flash is bypassed automatically
    called_models.clear()
    r2 = client.post("/api/chat", json={"prompt": "Explain photosynthesis in simple terms"})
    assert r2.status_code == 200
    assert called_models[0].startswith("grok")
