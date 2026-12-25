"""Clearly labeled local simulation adapter for out-of-the-box hackathon demos."""

from __future__ import annotations

import asyncio
import time

from backend.agent.analyzer import matches_keyword
from backend.config import Settings
from backend.models.base import ModelAdapter, ModelResult
from backend.models.profiles import ModelProfile
from backend.sustainability.estimator import estimate_tokens_heuristic
from backend.sustainability.methodology import PROVENANCE_ESTIMATED


def _any_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    return any(matches_keyword(text, kw) for kw in keywords)


def _build_demo_answer(prompt: str, profile: ModelProfile) -> str:
    p_lower = prompt.lower()
    if matches_keyword(p_lower, "photosynthesis"):
        core = (
            "Photosynthesis is how plants, algae, and some bacteria convert sunlight, water (H₂O), "
            "and carbon dioxide (CO₂) into glucose (stored chemical energy) and oxygen (O₂). "
            "It occurs in chloroplasts using chlorophyll in two stages: light-dependent reactions "
            "that capture solar energy as ATP/NADPH, and the Calvin cycle that fixes CO₂ into sugars."
        )
    elif _any_keyword(p_lower, ("python", "code", "function", "algorithm", "sql", "api", "c++", "debug")):
        core = (
            "Here is a structured approach for your technical request:\n"
            "1. Define clear input validation and typed data models.\n"
            "2. Separate business logic from I/O or database access.\n"
            "3. Handle edge cases, empty inputs, and timeouts explicitly.\n"
            "4. Add focused unit tests covering both happy and failure paths.\n\n"
            "```python\n"
            "def solve_task(items: list[float]) -> dict[str, float]:\n"
            "    if not items:\n"
            "        return {'count': 0, 'total': 0.0, 'average': 0.0}\n"
            "    total = sum(items)\n"
            "    return {'count': len(items), 'total': round(total, 4), 'average': round(total / len(items), 4)}\n"
            "```"
        )
    elif _any_keyword(p_lower, ("summarize", "summary", "tl;dr", "bullet")):
        core = (
            "Key takeaways:\n"
            "• Core objective: Focus on the primary decision or outcome described in the prompt.\n"
            "• Efficiency angle: Match compute effort to task complexity to avoid unnecessary overhead.\n"
            "• Recommended next step: Validate assumptions with concrete metrics before scaling."
        )
    elif _any_keyword(p_lower, ("esg", "carbon", "emission", "sustainability", "climate", "energy", "water")):
        core = (
            "Reducing the environmental footprint of AI workloads typically starts with three levers:\n"
            "1. **Model right-sizing:** Route low-complexity requests to smaller, lower-energy models.\n"
            "2. **Prompt & context efficiency:** Trim redundant tokens and cache repeated responses.\n"
            "3. **Transparent reporting:** Track energy (kWh), carbon (kg CO₂e), and water (L) with clear "
            "provenance labels ('estimated' vs 'provider-reported' vs 'unavailable')."
        )
    elif _any_keyword(p_lower, ("compare", "architecture", "design", "trade-off", "strategy", "analyze")):
        core = (
            "Comparative analysis framework:\n"
            "• **Option A (Low footprint):** Lower latency, energy, and cost; best when task complexity is low.\n"
            "• **Option B (Balanced tier):** Stronger reasoning and reliability with moderate energy overhead.\n"
            "• **Option C (Frontier tier):** Maximum capability for complex multi-step problems, but highest estimated CO₂e.\n\n"
            "Recommendation: Establish a task-specific quality threshold and select the lowest-impact model that clears it."
        )
    elif _any_keyword(p_lower, ("translate", "spanish", "french", "hindi", "german")):
        core = (
            "Demo mode does not run live multilingual neural translation. "
            "Configure `OLLAMA_ENABLED=true`, `GROK_API_KEY`, or `GEMINI_API_KEY` in `.env` "
            "for live translation responses."
        )
    else:
        snippet = prompt.strip()
        if len(snippet) > 140:
            snippet = snippet[:137] + "..."
        core = (
            f"Regarding your request (\"{snippet}\"): EcoGen Insight analyzed the task and selected "
            f"**{profile.display_name}** as the lowest-impact model meeting the configured capability threshold. "
            "For live generative answers, configure Ollama, Grok, or Gemini in your server `.env` file."
        )

    notice = (
        f"\n\n---\n*[Demo Simulation Mode — generated locally without external LLM API keys via "
        f"`{profile.model_id}`. Token counts and sustainability metrics are estimated.]*"
    )
    return core + notice


class DemoSimulationAdapter(ModelAdapter):
    provider_name = "demo"

    def __init__(self, settings: Settings):
        self.settings = settings

    def is_available(self, profile: ModelProfile) -> bool:
        return bool(self.settings.demo_mode and profile.provider == "demo")

    async def generate(
        self,
        *,
        prompt: str,
        profile: ModelProfile,
        timeout_seconds: float,
    ) -> ModelResult:
        start = time.perf_counter()
        # Brief simulated latency proportional to model tier (fast for demo UX)
        delay_map = {
            "edge-tiny": 0.08,
            "efficient-small": 0.14,
            "balanced-medium": 0.22,
            "large-flagship": 0.32,
        }
        await asyncio.sleep(min(delay_map.get(profile.energy_tier, 0.12), timeout_seconds))

        answer = _build_demo_answer(prompt, profile)
        input_tokens = estimate_tokens_heuristic(prompt)
        output_tokens = estimate_tokens_heuristic(answer)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 1)

        return ModelResult(
            answer=answer,
            model_id=profile.model_id,
            provider=self.provider_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            status="success",
            token_source=PROVENANCE_ESTIMATED,
            is_simulated=True,
        )
