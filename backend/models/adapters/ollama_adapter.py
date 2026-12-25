"""Local Ollama adapter."""

from __future__ import annotations

import time

import httpx

from backend.config import Settings
from backend.models.base import ModelAdapter, ModelResult
from backend.models.profiles import ModelProfile
from backend.sustainability.methodology import (
    PROVENANCE_ESTIMATED,
    PROVENANCE_PROVIDER_REPORTED,
    PROVENANCE_UNAVAILABLE,
)


class OllamaAdapter(ModelAdapter):
    provider_name = "ollama"

    def __init__(self, settings: Settings):
        self.settings = settings

    def is_available(self, profile: ModelProfile) -> bool:
        return bool(self.settings.ollama_enabled and profile.provider == "ollama")

    async def generate(
        self,
        *,
        prompt: str,
        profile: ModelProfile,
        timeout_seconds: float,
    ) -> ModelResult:
        start = time.perf_counter()
        url = f"{self.settings.ollama_base_url}/api/chat"
        payload = {
            "model": profile.provider_model_name,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(url, json=payload)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 1)

            if resp.status_code == 429:
                return ModelResult(
                    answer=None,
                    model_id=profile.model_id,
                    provider=self.provider_name,
                    input_tokens=None,
                    output_tokens=None,
                    latency_ms=latency_ms,
                    status="rate_limited",
                    token_source=PROVENANCE_UNAVAILABLE,
                    error_message="Ollama rate-limited the request.",
                )
            if resp.status_code >= 400:
                return ModelResult(
                    answer=None,
                    model_id=profile.model_id,
                    provider=self.provider_name,
                    input_tokens=None,
                    output_tokens=None,
                    latency_ms=latency_ms,
                    status="error",
                    token_source=PROVENANCE_UNAVAILABLE,
                    error_message=f"Ollama returned HTTP {resp.status_code}.",
                )

            data = resp.json()
            answer = (data.get("message") or {}).get("content") or ""
            in_tok = data.get("prompt_eval_count")
            out_tok = data.get("eval_count")
            tok_source = (
                PROVENANCE_PROVIDER_REPORTED
                if (isinstance(in_tok, int) and isinstance(out_tok, int))
                else PROVENANCE_ESTIMATED
            )
            return ModelResult(
                answer=answer,
                model_id=profile.model_id,
                provider=self.provider_name,
                input_tokens=in_tok if isinstance(in_tok, int) else None,
                output_tokens=out_tok if isinstance(out_tok, int) else None,
                latency_ms=latency_ms,
                status="success",
                token_source=tok_source,
            )
        except httpx.TimeoutException:
            return ModelResult(
                answer=None,
                model_id=profile.model_id,
                provider=self.provider_name,
                input_tokens=None,
                output_tokens=None,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 1),
                status="timeout",
                token_source=PROVENANCE_UNAVAILABLE,
                error_message="Ollama request timed out.",
            )
        except Exception:
            return ModelResult(
                answer=None,
                model_id=profile.model_id,
                provider=self.provider_name,
                input_tokens=None,
                output_tokens=None,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 1),
                status="unavailable",
                token_source=PROVENANCE_UNAVAILABLE,
                error_message="Ollama server is unreachable.",
            )
