"""Database schema definitions and idempotent migrations for SQLite."""

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL UNIQUE,
    session_id TEXT,
    timestamp TEXT NOT NULL,
    prompt_ref TEXT,
    prompt_storage_mode TEXT NOT NULL,
    prompt_chars INTEGER NOT NULL DEFAULT 0,
    task_category TEXT NOT NULL,
    complexity TEXT NOT NULL,
    routing_policy TEXT NOT NULL,
    selected_model TEXT NOT NULL,
    provider TEXT NOT NULL,
    routing_reason TEXT NOT NULL,
    routing_metadata_json TEXT,
    fallback_used INTEGER NOT NULL DEFAULT 0,
    router_overhead_ms REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    token_source TEXT NOT NULL DEFAULT 'unavailable',
    latency_ms REAL,
    status TEXT NOT NULL,
    error_message TEXT,
    energy_kwh REAL,
    carbon_kg_co2e REAL,
    water_liters REAL,
    estimated_cost_usd REAL,
    baseline_model TEXT,
    baseline_energy_kwh REAL,
    baseline_carbon_kg_co2e REAL,
    baseline_water_liters REAL,
    metric_source TEXT NOT NULL DEFAULT 'unavailable',
    calculation_method TEXT NOT NULL,
    methodology_version TEXT NOT NULL,
    data_quality TEXT NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 0,
    execution_region TEXT,
    region_label_type TEXT,
    carbon_intensity_gco2_kwh REAL,
    carbon_intensity_source TEXT
);

CREATE TABLE IF NOT EXISTS carbon_intensity_cache (
    zone TEXT PRIMARY KEY,
    carbon_intensity_gco2_kwh REAL,
    units TEXT NOT NULL DEFAULT 'gCO2e/kWh',
    source TEXT NOT NULL,
    is_estimated INTEGER NOT NULL DEFAULT 0,
    is_live INTEGER NOT NULL DEFAULT 0,
    data_timestamp TEXT,
    fetched_at TEXT NOT NULL,
    status TEXT NOT NULL,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_requests_timestamp ON requests(timestamp);
CREATE INDEX IF NOT EXISTS idx_requests_model ON requests(selected_model);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_session ON requests(session_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_user ON user_sessions(user_id);
"""

# Safe additive migrations for existing SQLite databases created before regional carbon tracking.
REQUESTS_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("execution_region", "TEXT"),
    ("region_label_type", "TEXT"),
    ("carbon_intensity_gco2_kwh", "REAL"),
    ("carbon_intensity_source", "TEXT"),
)
