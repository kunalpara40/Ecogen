# EcoGen Insight

An AI-powered sustainability platform that routes incoming prompts to the lowest-impact model meeting the task's quality threshold, tracks per-request environmental estimates with explicit provenance labels, and generates downloadable ESG-oriented PDF & CSV reports.

Built strictly to the MVP scope in [`PRD (1).md`](PRD%20(1).md):
- **Frontend:** Plain HTML, CSS, and vanilla JavaScript (served directly by FastAPI, zero frontend build step).
- **Backend:** FastAPI REST API + modular router, model manager, sustainability estimator, SQLite persistence, and ReportLab PDF/CSV reporting.

## Project Structure

```text
├── frontend/
│   ├── index.html          # Chat & Router, Dashboard, ESG Reports & Methodology UI
│   ├── styles.css          # Responsive eco-editorial styling
│   └── app.js              # Vanilla JS client & inline SVG charts
├── backend/
│   ├── main.py             # FastAPI entrypoint & static frontend hosting
│   ├── config.py           # Environment-driven server settings
│   ├── api/                # /api/chat, /api/analytics/*, /api/reports/esg
│   ├── agent/              # Prompt analyzer, routing policy, model router
│   ├── models/             # Model manager, capability profiles, provider adapters
│   │   └── adapters/       # Ollama, OpenAI-compatible, Gemini, Demo Simulation
│   ├── sustainability/     # Documented methodology & estimator
│   ├── database/           # SQLite schema, connection & repository
│   ├── reporting/          # 9-section PDF & CSV ESG report generator
│   ├── tests/              # Pytest unit & end-to-end API tests
│   └── requirements.txt
├── .env.example
└── .gitignore
```

## Quick Start

1. **Install dependencies:**
   ```bash
   pip install -r backend/requirements.txt
   ```

2. **Optional — configure live LLM providers:**
   Copy `.env.example` to `.env` and enable any of:
   - `OLLAMA_ENABLED=true` (local Ollama models)
   - `GROK_API_KEY=...` (xAI Grok API; also accepts `XAI_API_KEY`)
   - `GEMINI_API_KEY=...` (Google Gemini REST API)

   When no live provider is configured and `DEMO_MODE=true` (the default), a clearly labeled local **Demo Simulation Mode** adapter is used so the app works immediately out of the box.

3. **Run the server:**
   ```bash
   uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
   ```
   Open `http://127.0.0.1:8000` in your browser.

4. **Run automated tests:**
   ```bash
   pytest -v
   ```

## API Endpoints

- `GET /api/health` — Backend health and configured provider availability.
- `POST /api/chat` — Analyze prompt, route to lowest-impact eligible model, log sustainability record, return answer + metrics + candidate comparison.
- `GET /api/analytics/summary?start_date=&end_date=` — Aggregated usage, energy, carbon, water, latency, savings vs baseline, and daily trends.
- `GET /api/analytics/models?start_date=&end_date=` — Per-model usage and impact breakdown.
- `GET /api/reports/esg?start_date=&end_date=&format=pdf|csv` — Downloadable ESG-oriented PDF report (9 sections) or raw CSV export.
- `GET /api/models` — Configured model capability & impact profiles.
- `GET /api/methodology` — Documented formulas, configurable factors, and known limitations.
- `GET /api/requests` — Privacy-safe recent request audit log.

## Transparency & Limitations

EcoGen Insight generates **ESG-oriented internal estimates**, not certified regulatory compliance filings. Hosted model providers generally do not expose physical per-request electricity or water telemetry, so environmental metrics are explicitly labeled `estimated` or `unavailable` (never `measured`). API keys stay strictly server-side in environment variables and are never logged or exposed to the browser.

## One-Page Sustainability Framework: Measure → Evaluate → Reduce → Report

1. **Measure** — Capture per-request token counts, latency, execution/scenario region, and external CSV usage logs (`POST /api/import/csv`; sample at `sample_data/ai_usage_sample.csv`). Every figure is explicitly labeled `estimated`, `provider_reported`, or `unavailable`.
2. **Evaluate** — Assess individual Gen AI applications (`POST /api/assessments`) for monthly/yearly energy, CO₂e, water, and cost; compare saved assessments side by side; explore regional grid intensity via Carbon Intelligence; and view A–F Sustainability Health Check grades (`GET /api/analytics/health-check`).
3. **Reduce** — Route prompts through the quality-constrained AI router (`balanced`, `eco_first`, `quality_first`) with cross-provider failover, and generate per-assessment reduction strategies (smaller model, shorter prompts, output caps, caching, lower-carbon region) with explicit baselines and assumptions.
4. **Report** — Isolate data per authenticated organisation (Allianz and client companies), track CO₂ reduction targets (`GET/PUT /api/targets`), and export deterministic 9-section PDF and CSV ESG-oriented reports (`GET /api/reports/esg`) including methodology, assumptions, and limitations.
