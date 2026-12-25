"""Google Gemini REST API adapter."""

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


class GeminiAdapter(ModelAdapter):
    provider_name = "gemini"

    def __init__(self, settings: Settings):
        self.settings = settings

    def is_available(self, profile: ModelProfile) -> bool:
        return bool(self.settings.gemini_api_key and profile.provider == "gemini")

    async def generate(
        self,
        *,
        prompt: str,
        profile: ModelProfile,
        timeout_seconds: float,
    ) -> ModelResult:
        start = time.perf_counter()
        model_name = profile.provider_model_name.strip().removeprefix("models/")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:generateContent"
        )
        headers = {
            "x-goog-api-key": self.settings.gemini_api_key,
            "Content-Type": "application/json",
        }
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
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
                    error_message="Gemini rate limit exceeded. Please try again later.",
                )
            if resp.status_code >= 400:
                api_msg = ""
                try:
                    err_obj = (resp.json() or {}).get("error") or {}
                    if isinstance(err_obj.get("message"), str):
                        api_msg = f" {err_obj['message'][:180]}"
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
                    error_message=f"Gemini provider ({model_name}) returned HTTP {resp.status_code}.{api_msg}",
                )

            data = resp.json()
            candidates = data.get("candidates") or []
            parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
            answer = "".join(p.get("text", "") for p in parts)
            usage = data.get("usageMetadata") or {}
            in_tok = usage.get("promptTokenCount")
            out_tok = usage.get("candidatesTokenCount")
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
                error_message="Gemini request timed out.",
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
                error_message="Unable to reach the Gemini API.",
            )
