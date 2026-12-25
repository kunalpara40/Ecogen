"""Intelligent Model Router with quality-constrained eco optimization and fallback."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from backend.config import Settings
from backend.models.manager import ModelManager
from backend.models.profiles import ModelProfile
from backend.sustainability.estimator import estimate_impact
from backend.sustainability.methodology import PROVENANCE_ESTIMATED

from .analyzer import PromptAnalysis, analyze_prompt
from .routing_policy import POLICY_WEIGHTS, get_quality_threshold, normalize_policy


@dataclass
class RoutingDecision:
    analysis: PromptAnalysis
    policy: str
    quality_threshold: int
    selected_profile: ModelProfile
    fallback_chain: list[ModelProfile]
    routing_reason: str
    router_overhead_ms: float
    candidate_evaluations: list[dict[str, Any]] = field(default_factory=list)

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "analysis": self.analysis.to_dict(),
            "policy": self.policy,
            "quality_threshold": self.quality_threshold,
            "selected_model": self.selected_profile.model_id,
            "fallback_models": [p.model_id for p in self.fallback_chain],
            "router_overhead_ms": self.router_overhead_ms,
            "candidates": self.candidate_evaluations,
        }


class ModelRouter:
    def __init__(self, manager: ModelManager, settings: Settings):
        self.manager = manager
        self.settings = settings
        # In-memory circuit-breaker cooldown: model_id -> unix timestamp when healthy again
        self._cooldowns: dict[str, float] = {}

    def mark_unhealthy(self, model_id: str, cooldown_seconds: float = 60.0) -> None:
        """Temporarily deprioritize a model that returned 503/429/timeout/error."""
        self._cooldowns[model_id] = time.time() + max(5.0, cooldown_seconds)

    def mark_healthy(self, model_id: str) -> None:
        self._cooldowns.pop(model_id, None)

    def is_in_cooldown(self, model_id: str) -> bool:
        until = self._cooldowns.get(model_id)
        if until is None:
            return False
        if time.time() >= until:
            self._cooldowns.pop(model_id, None)
            return False
        return True

    @staticmethod
    def _prioritize_cross_provider(
        primary: ModelProfile,
        candidates: list[ModelProfile],
    ) -> list[ModelProfile]:
        """Put models from DIFFERENT providers before other models on the same provider."""
        seen: set[str] = {primary.model_id}
        different_provider: list[ModelProfile] = []
        same_provider: list[ModelProfile] = []
        for p in candidates:
            if p.model_id in seen:
                continue
            seen.add(p.model_id)
            if p.provider != primary.provider:
                different_provider.append(p)
            else:
                same_provider.append(p)
        return different_provider + same_provider

    def route(
        self,
        prompt: str,
        policy: str | None = None,
        prefer_live_only: bool = True,
    ) -> RoutingDecision:
        start = time.perf_counter()
        analysis = analyze_prompt(prompt)
        active_policy = normalize_policy(policy, self.settings.default_routing_policy)
        threshold = get_quality_threshold(analysis.task_category, analysis.complexity, active_policy)
        weights = POLICY_WEIGHTS[active_policy]

        all_available = self.manager.get_available_profiles(prefer_live_only=prefer_live_only)
        if not all_available:
            raise RuntimeError(
                "No AI models are currently available. Configure OLLAMA_ENABLED=true, "
                "GROK_API_KEY, GEMINI_API_KEY, or DEMO_MODE=true in your .env file."
            )

        # Prefer healthy models not currently in temporary cooldown; fall back to all if needed
        healthy = [p for p in all_available if not self.is_in_cooldown(p.model_id)]
        available = healthy if healthy else all_available
        cooldown_skipped = [p for p in all_available if p.model_id not in {h.model_id for h in available}]

        evaluations: list[dict[str, Any]] = []
        eligible: list[tuple[ModelProfile, dict[str, Any]]] = []

        # Precompute estimated impact for each available candidate for fair comparison
        raw_metrics: list[tuple[ModelProfile, int, float, float, float]] = []
        for profile in available:
            cap_score = profile.score_for_task(analysis.task_category)
            est = estimate_impact(
                input_tokens=analysis.estimated_input_tokens,
                output_tokens=analysis.estimated_output_tokens,
                energy_tier=profile.energy_tier,
                cost_in_per_1k_usd=profile.cost_in_per_1k_usd,
                cost_out_per_1k_usd=profile.cost_out_per_1k_usd,
                token_source=PROVENANCE_ESTIMATED,
                settings=self.settings,
                is_simulated=profile.is_simulated,
            )
            est_carbon = est.carbon_kg_co2e if est.carbon_kg_co2e is not None else 0.0
            est_energy = est.energy_kwh if est.energy_kwh is not None else 0.0
            est_cost = est.estimated_cost_usd if est.estimated_cost_usd is not None else 0.0
            raw_metrics.append((profile, cap_score, est_carbon, est_energy, est_cost))

        max_carbon = max((m[2] for m in raw_metrics), default=1.0) or 1.0
        max_latency = max((m[0].avg_latency_ms for m in raw_metrics), default=1.0) or 1.0
        max_cost = max((m[4] for m in raw_metrics), default=1.0) or 1.0

        for profile, cap_score, est_carbon, est_energy, est_cost in raw_metrics:
            meets_threshold = cap_score >= threshold
            norm_impact = est_carbon / max_carbon
            norm_latency = profile.avg_latency_ms / max_latency
            norm_cost = est_cost / max_cost
            norm_quality = cap_score / 100.0

            objective = (
                weights["impact"] * norm_impact
                + weights["latency"] * norm_latency
                + weights["cost"] * norm_cost
                - weights["quality"] * norm_quality
            )
            eval_entry = {
                "model_id": profile.model_id,
                "display_name": profile.display_name,
                "provider": profile.provider,
                "energy_tier": profile.energy_tier,
                "capability_score": cap_score,
                "meets_threshold": meets_threshold,
                "estimated_energy_kwh": round(est_energy, 8),
                "estimated_carbon_kg_co2e": round(est_carbon, 8),
                "avg_latency_ms": profile.avg_latency_ms,
                "objective_score": round(objective, 4),
            }
            evaluations.append(eval_entry)
            if meets_threshold:
                eligible.append((profile, eval_entry))

        escalated_note = ""
        if eligible:
            ranked = sorted(eligible, key=lambda item: (item[1]["objective_score"], item[1]["estimated_carbon_kg_co2e"]))
            selected_profile, selected_eval = ranked[0]
            raw_fallbacks = [p for p, _ in ranked[1:]]
            # Also append highest-capability non-eligible as last-resort fallback if needed
            for p, ev in sorted(
                [(p, e) for p, e in zip(available, evaluations) if not e["meets_threshold"]],
                key=lambda x: x[1]["capability_score"],
                reverse=True,
            ):
                if p.model_id != selected_profile.model_id:
                    raw_fallbacks.append(p)
            fallback_chain = self._prioritize_cross_provider(selected_profile, raw_fallbacks + cooldown_skipped)
        else:
            # No model met the strict threshold -> escalate to highest-capability available model
            ranked_all = sorted(
                zip(available, evaluations),
                key=lambda item: (item[1]["capability_score"], -item[1]["estimated_carbon_kg_co2e"]),
                reverse=True,
            )
            selected_profile, selected_eval = ranked_all[0]
            raw_fallbacks = [p for p, _ in ranked_all[1:]]
            fallback_chain = self._prioritize_cross_provider(selected_profile, raw_fallbacks + cooldown_skipped)
            escalated_note = (
                f" No available model met the strict threshold ({threshold}), "
                f"so the router selected the strongest available model ({selected_eval['capability_score']})."
            )

        if cooldown_skipped:
            skipped_names = ", ".join(p.model_id for p in cooldown_skipped)
            escalated_note += f" Temporarily bypassed overloaded model(s): {skipped_names}."

        eligible_count = len(eligible)
        reason = (
            f"Detected a {analysis.complexity}-complexity '{analysis.task_category}' task "
            f"(quality threshold {threshold}, policy '{active_policy}'). "
            f"Selected {selected_profile.display_name} (profile score {selected_eval['capability_score']}, "
            f"tier '{selected_profile.energy_tier}') as the best efficiency trade-off among "
            f"{eligible_count or len(available)} candidate(s).{escalated_note}"
        )

        overhead_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return RoutingDecision(
            analysis=analysis,
            policy=active_policy,
            quality_threshold=threshold,
            selected_profile=selected_profile,
            fallback_chain=fallback_chain,
            routing_reason=reason,
            router_overhead_ms=overhead_ms,
            candidate_evaluations=sorted(evaluations, key=lambda e: e["objective_score"]),
        )
