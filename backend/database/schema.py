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
    carbon_intensity_source TEXT,
    organisation TEXT NOT NULL DEFAULT 'Allianz'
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
    organisation TEXT NOT NULL DEFAULT 'Allianz',
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS organisations (
    org_key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    invite_code TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS co2_targets (
    organisation TEXT PRIMARY KEY,
    target_reduction_pct REAL NOT NULL,
    baseline_yearly_co2e_kg REAL,
    note TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id TEXT NOT NULL UNIQUE,
    organisation TEXT NOT NULL,
    app_name TEXT NOT NULL,
    model_size TEXT NOT NULL,
    requests_per_day INTEGER NOT NULL,
    avg_input_tokens INTEGER NOT NULL,
    avg_output_tokens INTEGER NOT NULL,
    region TEXT,
    carbon_intensity_gco2_kwh REAL NOT NULL,
    carbon_intensity_source TEXT NOT NULL,
    monthly_energy_kwh REAL NOT NULL,
    yearly_energy_kwh REAL NOT NULL,
    monthly_co2e_kg REAL NOT NULL,
    yearly_co2e_kg REAL NOT NULL,
    monthly_water_liters REAL,
    yearly_water_liters REAL,
    monthly_cost_usd REAL,
    yearly_cost_usd REAL,
    data_quality TEXT NOT NULL,
    strategies_json TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_requests_timestamp ON requests(timestamp);
CREATE INDEX IF NOT EXISTS idx_requests_model ON requests(selected_model);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_session ON requests(session_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_user ON user_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_assessments_org ON app_assessments(organisation);
"""

# Safe additive migrations for existing SQLite databases created before regional carbon tracking.
REQUESTS_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("execution_region", "TEXT"),
    ("region_label_type", "TEXT"),
    ("carbon_intensity_gco2_kwh", "REAL"),
    ("carbon_intensity_source", "TEXT"),
    ("organisation", "TEXT NOT NULL DEFAULT 'Allianz'"),
)

USERS_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("organisation", "TEXT NOT NULL DEFAULT 'Allianz'"),
)
