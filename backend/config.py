"""Centralized server-side configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_float(value: str | None, default: float) -> float:
    if value is None or value.strip() == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _parse_int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable application settings. Secrets are never serialized to clients."""

    app_name: str = "EcoGen Insight"
    app_version: str = "1.0.0"
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    database_path: str = field(
        default_factory=lambda: os.getenv("DATABASE_PATH", str(PROJECT_ROOT / "data" / "ecogen_insight.db"))
    )
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",")
            if o.strip()
        )
    )

    demo_mode: bool = field(default_factory=lambda: _parse_bool(os.getenv("DEMO_MODE"), True))
    prompt_storage_mode: str = field(
        default_factory=lambda: os.getenv("PROMPT_STORAGE_MODE", "redacted").strip().lower()
    )
    max_prompt_chars: int = field(default_factory=lambda: _parse_int(os.getenv("MAX_PROMPT_CHARS"), 8000))
    request_timeout_seconds: float = field(
        default_factory=lambda: _parse_float(os.getenv("REQUEST_TIMEOUT_SECONDS"), 90.0)
    )

    default_routing_policy: str = field(
        default_factory=lambda: os.getenv("DEFAULT_ROUTING_POLICY", "balanced").strip().lower()
    )
    baseline_model_id: str = field(
        default_factory=lambda: os.getenv("BASELINE_MODEL_ID", "hosted-large-flagship").strip()
    )

    # Sustainability methodology parameters
    grid_carbon_intensity_kg_per_kwh: float = field(
        default_factory=lambda: _parse_float(os.getenv("GRID_CARBON_INTENSITY_KG_PER_KWH"), 0.418)
    )
    grid_carbon_intensity_source: str = field(
        default_factory=lambda: os.getenv(
            "GRID_CARBON_INTENSITY_SOURCE",
            "Configurable global-average reference factor (IEA-style 0.418 kg CO2e/kWh); not region-specific telemetry.",
        )
    )
    datacenter_pue: float = field(
        default_factory=lambda: _parse_float(os.getenv("DATACENTER_PUE"), 1.18)
    )
    enable_water_estimates: bool = field(
        default_factory=lambda: _parse_bool(os.getenv("ENABLE_WATER_ESTIMATES"), True)
    )
    water_liters_per_kwh: float = field(
        default_factory=lambda: _parse_float(os.getenv("WATER_LITERS_PER_KWH"), 1.80)
    )
    water_estimate_source: str = field(
        default_factory=lambda: os.getenv(
            "WATER_ESTIMATE_SOURCE",
            "Configurable cooling+grid reference factor (1.80 L/kWh); illustrative estimate only, not physical telemetry.",
        )
    )

    # Optional live provider settings (kept strictly server-side)
    ollama_enabled: bool = field(default_factory=lambda: _parse_bool(os.getenv("OLLAMA_ENABLED"), False))
    ollama_base_url: str = field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    )
    ollama_small_model: str = field(default_factory=lambda: os.getenv("OLLAMA_SMALL_MODEL", "llama3.2:1b"))
    ollama_medium_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MEDIUM_MODEL", "llama3.2:3b"))

    grok_api_key: str = field(
        default_factory=lambda: (os.getenv("GROK_API_KEY") or os.getenv("XAI_API_KEY") or "").strip(),
        repr=False,
    )
    grok_base_url: str = field(
        default_factory=lambda: os.getenv("GROK_BASE_URL", "https://api.x.ai/v1").rstrip("/")
    )
    grok_small_model: str = field(default_factory=lambda: os.getenv("GROK_SMALL_MODEL", "grok-3-mini"))
    grok_large_model: str = field(default_factory=lambda: os.getenv("GROK_LARGE_MODEL", "grok-3"))

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip(), repr=False)
    gemini_flash_model: str = field(default_factory=lambda: os.getenv("GEMINI_FLASH_MODEL", "gemini-3.5-flash-lite"))
    gemini_pro_model: str = field(default_factory=lambda: os.getenv("GEMINI_PRO_MODEL", "gemini-3.8-flash"))

    # Regional Carbon Intensity Map settings
    # Electricity Maps API key MUST remain server-side only (never sent to browser).
    electricity_maps_api_key: str = field(
        default_factory=lambda: os.getenv("ELECTRICITY_MAPS_API_KEY", "").strip(),
        repr=False,
    )
    electricity_maps_base_url: str = field(
        default_factory=lambda: os.getenv("ELECTRICITY_MAPS_BASE_URL", "https://api.electricitymap.org").rstrip("/")
    )
    carbon_intensity_cache_ttl_seconds: int = field(
        default_factory=lambda: _parse_int(os.getenv("CARBON_INTENSITY_CACHE_TTL_SECONDS"), 900)
    )
    carbon_intensity_timeout_seconds: float = field(
        default_factory=lambda: _parse_float(os.getenv("CARBON_INTENSITY_TIMEOUT_SECONDS"), 10.0)
    )
    default_execution_region: str = field(
        default_factory=lambda: os.getenv("DEFAULT_EXECUTION_REGION", "").strip().upper()
    )
    # Browser-restricted Google Maps JavaScript API key (restrict by HTTP referrer in Google Cloud Console).
    google_maps_api_key: str = field(
        default_factory=lambda: os.getenv("GOOGLE_MAPS_API_KEY", "").strip(),
        repr=False,
    )

    def resolve_db_path(self) -> Path:
        if self.database_path == ":memory:":
            return Path(":memory:")
        path = Path(self.database_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


def get_settings() -> Settings:
    return Settings()
