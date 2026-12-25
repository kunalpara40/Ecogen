"""Configuration-driven model capability and impact profiles."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from backend.config import Settings


@dataclass(frozen=True)
class ModelProfile:
    model_id: str
    display_name: str
    provider: str  # "ollama" | "openai" | "gemini" | "demo"
    provider_model_name: str
    energy_tier: str  # matches MODEL_ENERGY_FACTORS keys
    capability_scores: dict[str, int]  # task category -> 1..100 validated profile score
    avg_latency_ms: int
    cost_in_per_1k_usd: float
    cost_out_per_1k_usd: float
    is_local: bool
    is_simulated: bool
    description: str

    def score_for_task(self, task_category: str) -> int:
        return self.capability_scores.get(task_category, self.capability_scores.get("general_qa", 50))

    def to_public_dict(self, available: bool) -> dict[str, Any]:
        d = asdict(self)
        d["available"] = available
        return d


def build_model_profiles(settings: Settings) -> list[ModelProfile]:
    """Build catalog of candidate model profiles from environment settings.

    Note: Capability scores are configuration-driven MVP profile tiers for
    demonstration and task-based routing, NOT universal external benchmark claims.
    """
    profiles: list[ModelProfile] = [
        # --- Live Ollama Local Profiles ---
        ModelProfile(
            model_id="local-ollama-small",
            display_name=f"Ollama Local ({settings.ollama_small_model})",
            provider="ollama",
            provider_model_name=settings.ollama_small_model,
            energy_tier="edge-tiny",
            capability_scores={
                "classification": 78,
                "explanation": 68,
                "summarization": 66,
                "translation": 64,
                "general_qa": 66,
                "creative_writing": 58,
                "coding": 45,
                "reasoning": 44,
                "data_analysis": 46,
            },
            avg_latency_ms=650,
            cost_in_per_1k_usd=0.0,
            cost_out_per_1k_usd=0.0,
            is_local=True,
            is_simulated=False,
            description="Ultra-light local model suited for simple classification, Q&A, and short summaries.",
        ),
        ModelProfile(
            model_id="local-ollama-medium",
            display_name=f"Ollama Local ({settings.ollama_medium_model})",
            provider="ollama",
            provider_model_name=settings.ollama_medium_model,
            energy_tier="efficient-small",
            capability_scores={
                "classification": 84,
                "explanation": 78,
                "summarization": 77,
                "translation": 75,
                "general_qa": 76,
                "creative_writing": 72,
                "coding": 64,
                "reasoning": 63,
                "data_analysis": 64,
            },
            avg_latency_ms=1100,
            cost_in_per_1k_usd=0.0,
            cost_out_per_1k_usd=0.0,
            is_local=True,
            is_simulated=False,
            description="Compact local model balancing low energy with stronger explanations and summaries.",
        ),
        # --- Live xAI Grok Profiles ---
        ModelProfile(
            model_id="grok-efficient-small",
            display_name=f"Grok ({settings.grok_small_model})",
            provider="grok",
            provider_model_name=settings.grok_small_model,
            energy_tier="efficient-small",
            capability_scores={
                "classification": 88,
                "explanation": 85,
                "summarization": 84,
                "translation": 84,
                "general_qa": 84,
                "creative_writing": 80,
                "coding": 78,
                "reasoning": 79,
                "data_analysis": 77,
            },
            avg_latency_ms=850,
            cost_in_per_1k_usd=0.00030,
            cost_out_per_1k_usd=0.00050,
            is_local=False,
            is_simulated=False,
            description="Compact Grok model suitable for everyday prompts with lower estimated footprint.",
        ),
        ModelProfile(
            model_id="grok-large-flagship",
            display_name=f"Grok ({settings.grok_large_model})",
            provider="grok",
            provider_model_name=settings.grok_large_model,
            energy_tier="large-flagship",
            capability_scores={
                "classification": 95,
                "explanation": 95,
                "summarization": 94,
                "translation": 94,
                "general_qa": 95,
                "creative_writing": 93,
                "coding": 94,
                "reasoning": 95,
                "data_analysis": 94,
            },
            avg_latency_ms=1800,
            cost_in_per_1k_usd=0.00300,
            cost_out_per_1k_usd=0.01500,
            is_local=False,
            is_simulated=False,
            description="Frontier Grok model reserved for high-complexity reasoning, coding, and deep analysis.",
        ),
        # --- Live Google Gemini Profiles ---
        ModelProfile(
            model_id="gemini-flash",
            display_name=f"Gemini ({settings.gemini_flash_model})",
            provider="gemini",
            provider_model_name=settings.gemini_flash_model,
            energy_tier="efficient-small",
            capability_scores={
                "classification": 88,
                "explanation": 85,
                "summarization": 85,
                "translation": 86,
                "general_qa": 84,
                "creative_writing": 80,
                "coding": 77,
                "reasoning": 75,
                "data_analysis": 76,
            },
            avg_latency_ms=850,
            cost_in_per_1k_usd=0.00010,
            cost_out_per_1k_usd=0.00040,
            is_local=False,
            is_simulated=False,
            description="Fast, efficient Gemini model for everyday tasks and low-latency workloads.",
        ),
        ModelProfile(
            model_id="gemini-pro",
            display_name=f"Gemini ({settings.gemini_pro_model})",
            provider="gemini",
            provider_model_name=settings.gemini_pro_model,
            energy_tier="balanced-medium",
            capability_scores={
                "classification": 94,
                "explanation": 94,
                "summarization": 93,
                "translation": 93,
                "general_qa": 93,
                "creative_writing": 91,
                "coding": 92,
                "reasoning": 93,
                "data_analysis": 92,
            },
            avg_latency_ms=1750,
            cost_in_per_1k_usd=0.00125,
            cost_out_per_1k_usd=0.00500,
            is_local=False,
            is_simulated=False,
            description="High-capability Gemini model suited for complex coding, analysis, and multi-step reasoning.",
        ),
        # --- Built-in Demo Simulation Profiles (used only when DEMO_MODE=true) ---
        ModelProfile(
            model_id="eco-tiny-local",
            display_name="Eco-Tiny 1.5B (Demo Sim)",
            provider="demo",
            provider_model_name="eco-tiny-sim",
            energy_tier="edge-tiny",
            capability_scores={
                "classification": 80,
                "explanation": 72,
                "summarization": 70,
                "translation": 68,
                "general_qa": 70,
                "creative_writing": 60,
                "coding": 48,
                "reasoning": 46,
                "data_analysis": 50,
            },
            avg_latency_ms=260,
            cost_in_per_1k_usd=0.0,
            cost_out_per_1k_usd=0.0,
            is_local=True,
            is_simulated=True,
            description="Simulated ultra-light local model for simple explanations, classification, and short Q&A.",
        ),
        ModelProfile(
            model_id="eco-small-mini",
            display_name="Eco-Small Mini (Demo Sim)",
            provider="demo",
            provider_model_name="eco-small-sim",
            energy_tier="efficient-small",
            capability_scores={
                "classification": 88,
                "explanation": 84,
                "summarization": 84,
                "translation": 84,
                "general_qa": 82,
                "creative_writing": 79,
                "coding": 75,
                "reasoning": 74,
                "data_analysis": 75,
            },
            avg_latency_ms=420,
            cost_in_per_1k_usd=0.00015,
            cost_out_per_1k_usd=0.00060,
            is_local=False,
            is_simulated=True,
            description="Simulated compact hosted model for medium tasks, summaries, and standard coding.",
        ),
        ModelProfile(
            model_id="balanced-mid-pro",
            display_name="Balanced-Mid 14B (Demo Sim)",
            provider="demo",
            provider_model_name="balanced-mid-sim",
            energy_tier="balanced-medium",
            capability_scores={
                "classification": 92,
                "explanation": 90,
                "summarization": 90,
                "translation": 89,
                "general_qa": 89,
                "creative_writing": 87,
                "coding": 86,
                "reasoning": 86,
                "data_analysis": 87,
            },
            avg_latency_ms=680,
            cost_in_per_1k_usd=0.00080,
            cost_out_per_1k_usd=0.00240,
            is_local=False,
            is_simulated=True,
            description="Simulated mid-tier model for multi-step coding, structured writing, and data analysis.",
        ),
        ModelProfile(
            model_id="hosted-large-flagship",
            display_name="Flagship-Large 70B+ (Demo Sim)",
            provider="demo",
            provider_model_name="flagship-large-sim",
            energy_tier="large-flagship",
            capability_scores={
                "classification": 96,
                "explanation": 96,
                "summarization": 95,
                "translation": 95,
                "general_qa": 96,
                "creative_writing": 94,
                "coding": 95,
                "reasoning": 96,
                "data_analysis": 95,
            },
            avg_latency_ms=1150,
            cost_in_per_1k_usd=0.00250,
            cost_out_per_1k_usd=0.01000,
            is_local=False,
            is_simulated=True,
            description="Simulated frontier model used for complex tasks and as the default baseline comparator.",
        ),
    ]
    return profiles
