"""Lightweight rule-based prompt/task analyzer with low routing overhead."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from backend.sustainability.estimator import estimate_tokens_heuristic


@dataclass(frozen=True)
class PromptAnalysis:
    task_category: str
    complexity: str  # "low" | "medium" | "high"
    confidence: float  # 0.0..1.0
    estimated_input_tokens: int
    estimated_output_tokens: int
    word_count: int
    signals: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "coding": (
        "code", "python", "javascript", "typescript", "java", "c++", "sql", "query",
        "function", "class", "algorithm", "debug", "bug", "traceback", "refactor",
        "api", "endpoint", "regex", "script", "compile", "docker", "fastapi", "html", "css",
    ),
    "data_analysis": (
        "dataset", "dataframe", "statistics", "correlation", "regression", "kpi",
        "forecast", "anomaly", "variance", "distribution", "csv", "metrics", "trend",
        "analyze data", "time series", "dashboard", "spreadsheet",
    ),
    "reasoning": (
        "prove", "derive", "theorem", "multi-step", "step-by-step", "trade-off",
        "tradeoff", "architecture", "system design", "root cause", "evaluate",
        "compare and contrast", "critique", "decision matrix", "strategic", "optimize",
    ),
    "summarization": (
        "summarize", "summary", "tl;dr", "tldr", "key takeaways", "bullet points",
        "condense", "recap", "abstract", "executive summary",
    ),
    "classification": (
        "classify", "categorize", "sentiment", "label", "tag this", "spam",
        "yes or no", "true or false", "intent", "extract entity",
    ),
    "translation": (
        "translate", "translation", "in spanish", "in french", "in german",
        "in hindi", "in japanese", "in chinese", "localize",
    ),
    "creative_writing": (
        "write a story", "poem", "essay", "blog post", "slogan", "tagline",
        "draft an email", "cover letter", "speech", "script for", "creative",
    ),
    "explanation": (
        "explain", "what is", "how does", "how do", "why does", "define",
        "in simple terms", "eli5", "overview of", "concept of", "difference between",
    ),
}

_HIGH_COMPLEXITY_MARKERS = (
    "step-by-step", "multi-step", "production", "distributed", "scalable",
    "security audit", "formal proof", "optimize", "trade-off", "tradeoff",
    "system design", "architecture", "comprehensive", "in-depth", "detailed analysis",
    "benchmark", "enterprise", "edge cases", "concurrency", "deadlock",
    "prove", "derive", "evaluate", "regulatory", "esg report",
)

_LOW_COMPLEXITY_MARKERS = (
    "in simple terms", "simply", "briefly", "short", "one sentence", "eli5",
    "quick", "yes or no", "true or false", "tldr", "tl;dr", "define ",
)


def matches_keyword(text: str, keyword: str) -> bool:
    """Match a keyword or phrase on non-alphanumeric boundaries.

    Unlike naive substring checks, this prevents 'api' matching 'capital'.
    Unlike ``\\b``, it still works for symbols such as 'c++' and 'tl;dr'.
    """
    kw = keyword.strip().lower()
    if not kw:
        return False
    pattern = rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])"
    return re.search(pattern, text) is not None


def analyze_prompt(prompt: str) -> PromptAnalysis:
    """Classify task category and complexity with minimal latency."""
    cleaned = prompt.strip()
    lower = cleaned.lower()
    words = re.findall(r"\S+", cleaned)
    word_count = len(words)
    signals: list[str] = []

    # Category scoring (whole-word/phrase boundary matching)
    scores: dict[str, int] = {}
    for category, keywords in _CATEGORY_KEYWORDS.items():
        hits = [kw for kw in keywords if matches_keyword(lower, kw)]
        if hits:
            scores[category] = len(hits)
            if len(hits) >= 2:
                signals.append(f"category:{category}({len(hits)} hits)")

    if scores:
        task_category = max(scores.items(), key=lambda item: (item[1], item[0] in {"coding", "reasoning"}))[0]
        top_hits = scores[task_category]
        confidence = min(0.95, 0.62 + 0.12 * top_hits)
    else:
        task_category = "general_qa"
        confidence = 0.55
        signals.append("category:default_general_qa")

    # Code block detection boosts coding category
    if "```" in cleaned or re.search(r"\b(def |class |SELECT |INSERT |import )\b", cleaned):
        task_category = "coding"
        confidence = max(confidence, 0.85)
        signals.append("detected_code_syntax")

    # Complexity scoring
    complexity_score = 0
    if word_count <= 14:
        complexity_score -= 1
    elif word_count >= 55:
        complexity_score += 2
        signals.append(f"long_prompt({word_count}_words)")
    elif word_count >= 28:
        complexity_score += 1
        signals.append(f"medium_prompt({word_count}_words)")

    high_hits = [m for m in _HIGH_COMPLEXITY_MARKERS if matches_keyword(lower, m)]
    if high_hits:
        complexity_score += min(3, len(high_hits) + 1)
        signals.append(f"high_markers({', '.join(high_hits[:3])})")

    low_hits = [m for m in _LOW_COMPLEXITY_MARKERS if matches_keyword(lower, m)]
    if low_hits:
        complexity_score -= min(2, len(low_hits))
        signals.append(f"low_markers({', '.join(low_hits[:2])})")

    if task_category in {"coding", "reasoning", "data_analysis"}:
        complexity_score += 1
    if task_category in {"classification", "explanation"} and word_count <= 18 and not high_hits:
        complexity_score -= 1

    # Question mark count hints at multi-part prompt
    q_count = cleaned.count("?")
    if q_count >= 2:
        complexity_score += 1
        signals.append(f"multi_question({q_count})")

    if complexity_score >= 3:
        complexity = "high"
    elif complexity_score >= 1:
        complexity = "medium"
    else:
        complexity = "low"

    # Low confidence on ambiguous non-trivial prompts avoids undersizing
    if confidence < 0.6 and word_count >= 25 and complexity == "low":
        complexity = "medium"
        signals.append("confidence_safety_bump")

    est_in = estimate_tokens_heuristic(cleaned)
    out_multiplier = {"low": 120, "medium": 260, "high": 480}[complexity]
    if task_category == "classification":
        out_multiplier = min(out_multiplier, 45)
    elif task_category == "coding":
        out_multiplier = int(out_multiplier * 1.25)

    return PromptAnalysis(
        task_category=task_category,
        complexity=complexity,
        confidence=round(confidence, 2),
        estimated_input_tokens=est_in,
        estimated_output_tokens=out_multiplier,
        word_count=word_count,
        signals=signals,
    )
