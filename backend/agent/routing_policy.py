"""Configuration-driven routing thresholds and optimization policies."""

from __future__ import annotations

VALID_POLICIES = ("balanced", "eco_first", "quality_first")

# Minimum required capability score (1..100) by (task_category, complexity).
# Ensures the router does NOT blindly choose the smallest model for hard tasks.
DEFAULT_QUALITY_THRESHOLDS: dict[str, dict[str, int]] = {
    "classification": {"low": 68, "medium": 78, "high": 88},
    "explanation": {"low": 68, "medium": 80, "high": 90},
    "summarization": {"low": 68, "medium": 80, "high": 90},
    "translation": {"low": 66, "medium": 80, "high": 88},
    "general_qa": {"low": 68, "medium": 80, "high": 90},
    "creative_writing": {"low": 70, "medium": 82, "high": 90},
    "coding": {"low": 72, "medium": 84, "high": 92},
    "reasoning": {"low": 72, "medium": 84, "high": 92},
    "data_analysis": {"low": 72, "medium": 84, "high": 91},
}

# Weights for normalized objective score (lower is better):
# score = w_impact * norm_impact + w_latency * norm_latency + w_cost * norm_cost - w_quality * norm_quality
POLICY_WEIGHTS: dict[str, dict[str, float]] = {
    "eco_first": {"impact": 0.65, "latency": 0.15, "cost": 0.15, "quality": 0.05},
    "balanced": {"impact": 0.45, "latency": 0.20, "cost": 0.15, "quality": 0.20},
    "quality_first": {"impact": 0.15, "latency": 0.10, "cost": 0.05, "quality": 0.70},
}


def normalize_policy(policy: str | None, fallback: str = "balanced") -> str:
    if not policy:
        return fallback if fallback in VALID_POLICIES else "balanced"
    p = policy.strip().lower()
    return p if p in VALID_POLICIES else (fallback if fallback in VALID_POLICIES else "balanced")


def get_quality_threshold(task_category: str, complexity: str, policy: str) -> int:
    cat_map = DEFAULT_QUALITY_THRESHOLDS.get(task_category, DEFAULT_QUALITY_THRESHOLDS["general_qa"])
    base = cat_map.get(complexity, 80)
    if policy == "quality_first":
        return min(95, base + 4)
    if policy == "eco_first":
        return max(60, base - 3)
    return base
