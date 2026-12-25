"""Tests for prompt analyzer and quality-constrained intelligent model router."""

from backend.agent.analyzer import analyze_prompt
from backend.agent.router import ModelRouter
from backend.config import Settings
from backend.models.manager import ModelManager


def _make_router() -> ModelRouter:
    settings = Settings(
        database_path=":memory:",
        demo_mode=True,
        ollama_enabled=False,
        grok_api_key="",
        gemini_api_key="",
    )
    return ModelRouter(ModelManager(settings), settings)


def test_simple_explanation_routes_to_low_impact_model():
    router = _make_router()
    decision = router.route("Explain photosynthesis in simple terms")
    assert decision.analysis.task_category == "explanation"
    assert decision.analysis.complexity == "low"
    assert decision.selected_profile.energy_tier == "edge-tiny"
    assert decision.routing_reason
    assert decision.router_overhead_ms >= 0


def test_complex_architecture_does_not_pick_tiny_model():
    router = _make_router()
    prompt = (
        "Design a scalable distributed architecture and analyze the trade-offs between "
        "latency, cost, security, and carbon footprint step-by-step for an enterprise multi-region AI service."
    )
    decision = router.route(prompt)
    assert decision.analysis.complexity == "high"
    assert decision.selected_profile.energy_tier != "edge-tiny"
    assert decision.selected_profile.score_for_task(decision.analysis.task_category) >= decision.quality_threshold


def test_coding_prompt_detected_and_routed():
    analysis = analyze_prompt("Write a Python function to parse CSV rows and handle missing values.")
    assert analysis.task_category == "coding"
    router = _make_router()
    decision = router.route("Write a Python function to parse CSV rows and handle missing values.")
    assert decision.selected_profile.energy_tier in {"efficient-small", "balanced-medium", "large-flagship"}


def test_quality_first_vs_eco_first_policies():
    router = _make_router()
    prompt = "Summarize the key takeaways of green software engineering in a short paragraph."
    eco = router.route(prompt, policy="eco_first")
    qual = router.route(prompt, policy="quality_first")
    assert qual.quality_threshold >= eco.quality_threshold
    assert qual.selected_profile.score_for_task(qual.analysis.task_category) >= eco.selected_profile.score_for_task(
        eco.analysis.task_category
    )
