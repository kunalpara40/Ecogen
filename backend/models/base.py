"""Common interface for all LLM provider adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from .profiles import ModelProfile


@dataclass
class ModelResult:
    answer: str | None
    model_id: str
    provider: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float
    status: str  # "success" | "error" | "timeout" | "rate_limited" | "unavailable"
    token_source: str  # "provider_reported" | "estimated" | "unavailable"
    error_message: str | None = None
    is_simulated: bool = False


class ModelAdapter(ABC):
    """Abstract adapter isolating provider APIs from routing logic."""

    provider_name: str

    @abstractmethod
    def is_available(self, profile: ModelProfile) -> bool:
        """Return True if the adapter has the credentials/config needed to invoke this profile."""

    @abstractmethod
    async def generate(
        self,
        *,
        prompt: str,
        profile: ModelProfile,
        timeout_seconds: float,
    ) -> ModelResult:
        """Invoke the underlying model and return a normalized ModelResult."""
