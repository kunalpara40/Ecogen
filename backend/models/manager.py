"""Model Manager orchestrating model profiles and provider adapters."""

from __future__ import annotations

from backend.config import Settings

from .adapters.demo_adapter import DemoSimulationAdapter
from .adapters.gemini_adapter import GeminiAdapter
from .adapters.grok_adapter import GrokAdapter
from .adapters.ollama_adapter import OllamaAdapter
from .base import ModelAdapter, ModelResult
from .profiles import ModelProfile, build_model_profiles


class ModelManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.profiles: list[ModelProfile] = build_model_profiles(settings)
        self.profile_map: dict[str, ModelProfile] = {p.model_id: p for p in self.profiles}
        self.adapters: dict[str, ModelAdapter] = {
            "ollama": OllamaAdapter(settings),
            "grok": GrokAdapter(settings),
            "gemini": GeminiAdapter(settings),
            "demo": DemoSimulationAdapter(settings),
        }

    def is_model_available(self, profile: ModelProfile) -> bool:
        adapter = self.adapters.get(profile.provider)
        return bool(adapter and adapter.is_available(profile))

    def get_available_profiles(self, prefer_live_only: bool = True) -> list[ModelProfile]:
        """Return currently configured/available model profiles.

        When live providers (Ollama, OpenAI, Gemini) are configured, prefer them
        over the built-in demo simulation profiles so real APIs are used automatically.
        """
        live = [p for p in self.profiles if not p.is_simulated and self.is_model_available(p)]
        if live and prefer_live_only:
            return live
        return [p for p in self.profiles if self.is_model_available(p)]

    def get_profile(self, model_id: str) -> ModelProfile | None:
        return self.profile_map.get(model_id)

    def get_baseline_profile(self) -> ModelProfile:
        configured = self.profile_map.get(self.settings.baseline_model_id)
        if configured:
            return configured
        return max(self.profiles, key=lambda p: p.cost_out_per_1k_usd)

    def list_public_profiles(self) -> list[dict]:
        return [p.to_public_dict(self.is_model_available(p)) for p in self.profiles]

    async def invoke(self, model_id: str, prompt: str) -> ModelResult:
        profile = self.profile_map.get(model_id)
        if profile is None:
            return ModelResult(
                answer=None,
                model_id=model_id,
                provider="unknown",
                input_tokens=None,
                output_tokens=None,
                latency_ms=0.0,
                status="unavailable",
                token_source="unavailable",
                error_message=f"Model '{model_id}' is not registered.",
            )
        adapter = self.adapters.get(profile.provider)
        if adapter is None or not adapter.is_available(profile):
            return ModelResult(
                answer=None,
                model_id=profile.model_id,
                provider=profile.provider,
                input_tokens=None,
                output_tokens=None,
                latency_ms=0.0,
                status="unavailable",
                token_source="unavailable",
                error_message=f"Provider '{profile.provider}' is not configured or unavailable.",
            )
        return await adapter.generate(
            prompt=prompt,
            profile=profile,
            timeout_seconds=self.settings.request_timeout_seconds,
        )
