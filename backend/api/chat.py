"""Chat & intelligent routing endpoint (POST /api/chat)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.api.auth import require_current_user
from backend.sustainability.estimator import estimate_impact, estimate_tokens_heuristic
from backend.sustainability.methodology import PROVENANCE_ESTIMATED, PROVENANCE_UNAVAILABLE

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="User prompt to route and answer.")
    session_id: str | None = Field(default=None, max_length=128)
    policy: str | None = Field(default=None, description="Optional routing policy: balanced | eco_first | quality_first")
    execution_region: str | None = Field(
        default=None,
        max_length=32,
        description="Optional estimation/scenario electricity grid zone (e.g., DE, FR, US-CAL-CISO).",
    )


def _format_prompt_ref(prompt: str, mode: str) -> str:
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]
    if mode == "hash_only":
        return f"sha256:{digest}"
    if mode == "full":
        return prompt[:2000]
    # Default: redacted privacy-safe preview + hash reference
    preview = " ".join(prompt.strip().split())
    if len(preview) > 80:
        preview = preview[:77] + "..."
    return f"{preview} [sha256:{digest}]"


@router.post("/chat")
async def chat_endpoint(
    payload: ChatRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    state = request.app.state
    settings = state.settings
    model_router = state.router
    model_manager = state.model_manager
    repo = state.repo

    prompt = payload.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt must not be empty.")
    if len(prompt) > settings.max_prompt_chars:
        raise HTTPException(
            status_code=413,
            detail=f"Prompt exceeds maximum allowed length of {settings.max_prompt_chars} characters.",
        )

    request_id = f"req_{uuid.uuid4().hex[:12]}"
    session_id = payload.session_id or f"sess_{uuid.uuid4().hex[:8]}"
    timestamp = datetime.now(timezone.utc).isoformat()
    prompt_ref = _format_prompt_ref(prompt, settings.prompt_storage_mode)

    try:
        decision = model_router.route(prompt, policy=payload.policy)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Resilient AI-agent failover: try selected model, then cross-provider fallbacks automatically
    candidates = [decision.selected_profile, *decision.fallback_chain]
    used_profile = decision.selected_profile
    fallback_used = False
    model_result = None
    attempt_errors: list[str] = []
    failed_provider_models: set[tuple[str, str]] = set()

    for idx, candidate in enumerate(candidates):
        key = (candidate.provider, candidate.provider_model_name)
        if key in failed_provider_models:
            continue
        res = await model_manager.invoke(candidate.model_id, prompt)
        if res.status == "success":
            used_profile = candidate
            model_result = res
            fallback_used = idx > 0
            model_router.mark_healthy(candidate.model_id)
            break
        # Temporarily cool down overloaded/failing models so subsequent requests route around them
        if res.status in {"error", "rate_limited", "timeout", "unavailable"}:
            cooldown = 90.0 if res.status in {"rate_limited", "timeout"} else 60.0
            model_router.mark_unhealthy(candidate.model_id, cooldown_seconds=cooldown)
        failed_provider_models.add(key)
        attempt_errors.append(f"{candidate.model_id}: {res.error_message or res.status}")
        model_result = res
        used_profile = candidate

    assert model_result is not None

    routing_reason = decision.routing_reason
    if fallback_used:
        routing_reason += (
            f" Agent failover triggered ({'; '.join(attempt_errors)}); "
            f"automatically switched to {used_profile.display_name}."
        )

    # Fill token heuristic only when call succeeded but provider omitted token counts
    input_tokens = model_result.input_tokens
    output_tokens = model_result.output_tokens
    token_source = model_result.token_source
    if model_result.status == "success" and (input_tokens is None or output_tokens is None):
        input_tokens = input_tokens if input_tokens is not None else estimate_tokens_heuristic(prompt)
        output_tokens = (
            output_tokens if output_tokens is not None else estimate_tokens_heuristic(model_result.answer or "")
        )
        token_source = PROVENANCE_ESTIMATED

    # Resolve regional carbon-intensity factor (scenario/estimation region, NOT assumed physical host)
    carbon_service = state.carbon_intensity_service
    requested_region = (payload.execution_region or settings.default_execution_region or "").strip().upper()
    execution_region: str | None = None
    region_label_type = "global_default"
    ci_override_kg: float | None = None
    ci_gco2_kwh: float | None = round(settings.grid_carbon_intensity_kg_per_kwh * 1000.0, 2)
    ci_source: str = settings.grid_carbon_intensity_source

    if requested_region:
        try:
            reg_data = await carbon_service.get_region_intensity(requested_region)
            execution_region = reg_data["zone"]
            if reg_data["carbon_intensity_gco2_kwh"] is not None:
                ci_gco2_kwh = reg_data["carbon_intensity_gco2_kwh"]
                ci_override_kg = ci_gco2_kwh / 1000.0
                ci_source = reg_data["source"]
                region_label_type = "scenario_estimation" if not reg_data["stale"] else "scenario_stale_cache"
            else:
                # Honest fallback to configured global average when live regional factor is unavailable
                region_label_type = "scenario_fallback_global_default"
                ci_source = f"Global default fallback ({reg_data['source']})"
        except KeyError:
            raise HTTPException(status_code=400, detail=f"Unsupported execution_region '{requested_region}'.")

    if model_result.status == "success":
        est = estimate_impact(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            energy_tier=used_profile.energy_tier,
            cost_in_per_1k_usd=used_profile.cost_in_per_1k_usd,
            cost_out_per_1k_usd=used_profile.cost_out_per_1k_usd,
            token_source=token_source,
            settings=settings,
            is_simulated=model_result.is_simulated,
            carbon_intensity_kg_per_kwh_override=ci_override_kg,
        )
        baseline_profile = model_manager.get_baseline_profile()
        base_est = estimate_impact(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            energy_tier=baseline_profile.energy_tier,
            cost_in_per_1k_usd=baseline_profile.cost_in_per_1k_usd,
            cost_out_per_1k_usd=baseline_profile.cost_out_per_1k_usd,
            token_source=token_source,
            settings=settings,
            is_simulated=model_result.is_simulated,
            carbon_intensity_kg_per_kwh_override=ci_override_kg,
        )
        baseline_model_id = baseline_profile.model_id
    else:
        est = estimate_impact(
            input_tokens=None,
            output_tokens=None,
            energy_tier=used_profile.energy_tier,
            cost_in_per_1k_usd=None,
            cost_out_per_1k_usd=None,
            token_source=PROVENANCE_UNAVAILABLE,
            settings=settings,
            is_simulated=False,
        )
        base_est = est
        baseline_model_id = model_manager.get_baseline_profile().model_id

    record = {
        "request_id": request_id,
        "session_id": session_id,
        "timestamp": timestamp,
        "prompt_ref": prompt_ref,
        "prompt_storage_mode": settings.prompt_storage_mode,
        "prompt_chars": len(prompt),
        "task_category": decision.analysis.task_category,
        "complexity": decision.analysis.complexity,
        "routing_policy": decision.policy,
        "selected_model": used_profile.model_id,
        "provider": used_profile.provider,
        "routing_reason": routing_reason,
        "routing_metadata": {
            **decision.to_metadata_dict(),
            "attempt_errors": attempt_errors,
        },
        "fallback_used": fallback_used,
        "router_overhead_ms": decision.router_overhead_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "token_source": token_source,
        "latency_ms": model_result.latency_ms,
        "status": model_result.status,
        "error_message": model_result.error_message,
        "energy_kwh": est.energy_kwh,
        "carbon_kg_co2e": est.carbon_kg_co2e,
        "water_liters": est.water_liters,
        "estimated_cost_usd": est.estimated_cost_usd,
        "baseline_model": baseline_model_id,
        "baseline_energy_kwh": base_est.energy_kwh,
        "baseline_carbon_kg_co2e": base_est.carbon_kg_co2e,
        "baseline_water_liters": base_est.water_liters,
        "metric_source": est.metric_source,
        "calculation_method": est.calculation_method,
        "methodology_version": est.methodology_version,
        "data_quality": est.data_quality,
        "is_simulated": model_result.is_simulated,
        "execution_region": execution_region,
        "region_label_type": region_label_type,
        "carbon_intensity_gco2_kwh": ci_gco2_kwh,
        "carbon_intensity_source": ci_source,
        "organisation": current_user["organisation"],
    }
    repo.save_request(record)

    if model_result.status != "success":
        raise HTTPException(
            status_code=502,
            detail={
                "request_id": request_id,
                "message": "All available models failed. " + " | ".join(attempt_errors),
                "selected_model": used_profile.model_id,
                "status": model_result.status,
                "attempt_errors": attempt_errors,
            },
        )

    carbon_saved = (
        round(base_est.carbon_kg_co2e - est.carbon_kg_co2e, 8)
        if (base_est.carbon_kg_co2e is not None and est.carbon_kg_co2e is not None)
        else None
    )

    return {
        "request_id": request_id,
        "session_id": session_id,
        "answer": model_result.answer,
        "selected_model": used_profile.model_id,
        "selected_model_display": used_profile.display_name,
        "provider": used_profile.provider,
        "energy_tier": used_profile.energy_tier,
        "routing_policy": decision.policy,
        "routing_reason": routing_reason,
        "fallback_used": fallback_used,
        "router_overhead_ms": decision.router_overhead_ms,
        "task_category": decision.analysis.task_category,
        "complexity": decision.analysis.complexity,
        "is_simulated": model_result.is_simulated,
        "candidates": decision.candidate_evaluations,
        "metrics": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "token_source": token_source,
            "latency_ms": model_result.latency_ms,
            "energy_kwh": est.energy_kwh,
            "carbon_kg_co2e": est.carbon_kg_co2e,
            "water_liters": est.water_liters,
            "estimated_cost_usd": est.estimated_cost_usd,
            "baseline_model": baseline_model_id,
            "baseline_carbon_kg_co2e": base_est.carbon_kg_co2e,
            "carbon_saved_kg_co2e": carbon_saved,
            "metric_source": est.metric_source,
            "methodology_version": est.methodology_version,
            "data_quality": est.data_quality,
            "execution_region": execution_region,
            "region_label_type": region_label_type,
            "carbon_intensity_gco2_kwh": ci_gco2_kwh,
            "carbon_intensity_source": ci_source,
        },
    }
