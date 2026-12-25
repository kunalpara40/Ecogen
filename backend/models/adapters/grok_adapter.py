"""xAI Grok API adapter (OpenAI-compatible chat completions endpoint)."""

from __future__ import annotations

import time

import httpx

from backend.config import Settings
from backend.models.base import ModelAdapter, ModelResult
from backend.models.profiles import ModelProfile
from backend.sustainability.methodology import (
    PROVENANCE_PROVIDER_REPORTED,
    PROVENANCE_UNAVAILABLE,
)


class GrokAdapter(ModelAdapter):
    provider_name = "grok"

    def __init__(self, settings: Settings):
        self.settings = settings

    def is_available(self, profile: ModelProfile) -> bool:
        return bool(self.settings.grok_api_key and profile.provider == "grok")

    async def generate(
        self,
        *,
        prompt: str,
        profile: ModelProfile,
        timeout_seconds: float,
    ) -> ModelResult:
        start = time.perf_counter()
        url = f"{self.settings.grok_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.grok_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": profile.provider_model_name,
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(url, headers=headers, json=payload)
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
                    error_message="Grok rate limit exceeded. Please try again later.",
                )
            if resp.status_code >= 400:
                api_msg = ""
                try:
                    err_data = resp.json() or {}
                    err_obj = err_data.get("error")
                    if isinstance(err_obj, dict) and isinstance(err_obj.get("message"), str):
                        api_msg = f" {err_obj['message'][:180]}"
                    elif isinstance(err_obj, str):
                        api_msg = f" {err_obj[:180]}"
                except Exception:
                    pass
                return ModelResult(
                    answer=None,
                    model_id=profile.model_id,
                    provider=self.provider_name,
                    input_tokens=None,
                    output_tokens=None,
                    latency_ms=latency_ms,
                    status="error",
                    token_source=PROVENANCE_UNAVAILABLE,
                    error_message=f"Grok API ({profile.provider_model_name}) returned HTTP {resp.status_code}.{api_msg}",
                )

            data = resp.json()
            choices = data.get("choices") or []
            answer = (choices[0].get("message") or {}).get("content", "") if choices else ""
            usage = data.get("usage") or {}
            in_tok = usage.get("prompt_tokens")
            out_tok = usage.get("completion_tokens")
            tok_source = (
                PROVENANCE_PROVIDER_REPORTED
                if (isinstance(in_tok, int) and isinstance(out_tok, int))
                else PROVENANCE_UNAVAILABLE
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
                error_message="Grok request timed out.",
            )
        except Exception:
            return ModelResult(
                answer=None,
                model_id=profile.model_id,
                provider=self.provider_name,
                input_tokens=None,
                output_tokens=None,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 1),
                status="error",
                token_source=PROVENANCE_UNAVAILABLE,
                error_message="Unable to reach the Grok API.",
            )
