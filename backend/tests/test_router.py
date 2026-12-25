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


def test_whole_word_keyword_matching_and_symbols():
    from backend.agent.analyzer import matches_keyword
    from backend.models.adapters.demo_adapter import _build_demo_answer
    from backend.models.profiles import ModelProfile

    # Regression: "capital" must NOT match "api"
    analysis = analyze_prompt("What is the capital of France?")
    assert analysis.task_category == "explanation"
    assert analysis.complexity == "low"
    assert matches_keyword("what is the capital of france?", "api") is False
    assert matches_keyword("design a rest api.", "api") is True

    # Symbols must still match
    cpp = analyze_prompt("Write a c++ program to sort integers")
    assert cpp.task_category == "coding"
    assert matches_keyword("write a c++ program", "c++") is True

    tldr = analyze_prompt("Give me a tl;dr of this memo")
    assert tldr.task_category == "summarization"
    assert matches_keyword("give me a tl;dr", "tl;dr") is True

    # Demo adapter must also avoid matching "api" inside "capital"
    dummy = ModelProfile(
        model_id="eco-tiny-local",
        display_name="Eco-Tiny",
        provider="demo",
        provider_model_name="eco-tiny-sim",
        energy_tier="edge-tiny",
        capability_scores={"explanation": 72},
        avg_latency_ms=260,
        cost_in_per_1k_usd=0.0,
        cost_out_per_1k_usd=0.0,
        is_local=True,
        is_simulated=True,
        description="test",
    )
    ans = _build_demo_answer("What is the capital of France?", dummy)
    assert "```python" not in ans
    assert "Key takeaways" in _build_demo_answer("Give me a tl;dr", dummy)
    assert "```python" in _build_demo_answer("Write a c++ helper", dummy)
