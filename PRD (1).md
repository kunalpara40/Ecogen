# EcoGen Insight — Product Requirements Document (PRD)

**Version:** 1.0  
**Status:** MVP scope / Hackathon build  
**Date:** 2026-12-25

---

## 1. Product Overview

### 1.1 Product Name
**EcoGen Insight**

### 1.2 Product Vision
Build an AI-powered sustainability platform that routes each user query to an appropriate AI model while balancing answer quality, energy use, carbon impact, latency, and cost. The platform records environmental-impact estimates for AI interactions and turns the collected data into dashboards and ESG-style reports.

### 1.3 Problem Statement
Generative AI workloads can consume electricity and water and contribute to carbon emissions through data-center operations and hardware lifecycles. Organizations often lack a practical way to understand the environmental footprint of their AI usage, compare model choices, and report sustainability indicators.

EcoGen Insight aims to provide:
- Intelligent model selection for incoming prompts.
- Per-request sustainability tracking with clear measurement/estimation labels.
- Aggregated usage insights and ESG-oriented reporting.
- Recommendations to reduce AI workload impact without sacrificing required answer quality.

### 1.4 Product Goals
1. Select a suitable, efficient model for each query.
2. Preserve an acceptable level of response quality.
3. Track model usage and environmental-impact estimates for each request.
4. Store records for historical analysis.
5. Generate ESG-style summaries and downloadable reports.
6. Make the system's routing and sustainability estimates explainable.

### 1.5 Out of Scope for the MVP
- Enterprise-wide integration with every cloud provider or AI platform.
- Guaranteed real-time measurement of physical energy or water consumption for hosted models.
- Certified ESG compliance or legal/regulatory certification.
- Full employee/department identity management and complex role-based access.
- Training new foundation models.
- React, Next.js, or other frontend frameworks.
- Automatic deployment to a production Kubernetes environment.

---

## 2. Target Users

### Primary User: Hackathon Demo User
- Submits prompts through a simple chat interface.
- Receives an answer from a selected model.
- Sees which model was selected and why.
- Can inspect environmental metrics associated with the request.

### Secondary User: Sustainability / ESG Reviewer
- Views aggregated AI usage and environmental indicators.
- Compares model usage and impact.
- Generates a report for a selected time period.
- Reviews methodology, assumptions, and data limitations.

---

## 3. MVP Scope and Features

### Feature 1: AI Chat Interface
**Description:** A simple web interface for submitting prompts and viewing answers.

**Frontend:** Plain HTML, CSS, and JavaScript.

**Requirements:**
- User can enter and submit a prompt.
- Display loading state while the backend processes the request.
- Show the generated answer.
- Show selected model and a brief routing explanation.
- Show request metrics when available.
- Display understandable errors if a model or API is unavailable.
- Keep a session-level conversation history in the interface if feasible.

**Acceptance Criteria:**
- A prompt can be submitted to the backend.
- The answer is displayed without reloading the page.
- The selected model and request ID are shown.
- Errors do not crash the interface.

### Feature 2: Intelligent Model Router / AI Agent
**Description:** Analyze each prompt and choose the lowest-impact model that is expected to meet the task's quality needs.

**Inputs:**
- User prompt.
- Task category and estimated complexity.
- Available models and their capabilities.
- Model latency, cost, and environmental-impact estimates.
- Required quality threshold or routing policy.

**Routing Process:**
1. Analyze the prompt's task type and complexity.
2. Determine the minimum capability/quality level needed.
3. Filter out models that are unavailable or unsuitable.
4. Estimate impact and operational trade-offs for eligible models.
5. Select the most efficient eligible model.
6. Record the decision and its reason.
7. Send the prompt to the selected model.
8. Optionally retry or escalate if the model fails or produces an inadequate result.

**Routing Policy:**
- Prefer lower environmental impact among models that meet the task's required quality.
- Do not always select the smallest model.
- Use task-specific benchmarks and validated capability profiles rather than invented universal accuracy scores.
- If confidence is low or the task is complex, route to a stronger model or use a fallback policy.

**Acceptance Criteria:**
- Router returns a model choice and a human-readable reason.
- Model choice is based on defined routing rules and available model profiles.
- Router logs its input features, selected model, and decision reason.
- If the selected model is unavailable, the system handles the failure or chooses an approved fallback.

### Feature 3: Model Manager
**Description:** A backend abstraction for calling different LLMs without coupling routing logic to a specific provider.

**Requirements:**
- Provide a common interface for all model adapters.
- Support a local model (for example, through Ollama) and/or a hosted API provider.
- Keep API keys in environment variables, never in frontend code or source control.
- Capture model name, provider, token usage when returned, response time, and request status.
- Handle timeouts, rate limits, provider errors, and unavailable models.

**Acceptance Criteria:**
- Router can invoke a model through the common interface.
- Provider credentials remain server-side.
- Failures are recorded and returned as safe, understandable errors.

### Feature 4: Sustainability Tracking Engine
**Description:** Record per-request AI usage and calculate environmental indicators using documented data sources and assumptions.

**Potential Metrics:**
- Input and output tokens.
- Model and provider.
- Request duration / latency.
- Energy use in kWh.
- Carbon emissions in kg CO₂e.
- Water use in liters, when a defensible methodology and data are available.
- Metric source and confidence / data-quality label.

**Calculation Guidance:**
- Prefer provider-reported or directly measured values when available.
- Otherwise use a documented estimation model with clearly stated assumptions.
- Carbon estimate should be based on energy and an appropriate grid carbon-intensity factor where possible.
- Water estimates may depend on data-center cooling, location, and electricity generation; do not present a generic estimate as a measured value.
- Avoid claiming physical real-time measurement unless the system actually has telemetry to support it.

**Acceptance Criteria:**
- Each successful request creates a sustainability record.
- Each metric is labeled as measured, provider-reported, or estimated.
- Missing values are stored as unavailable rather than fabricated.
- The calculation method and version are recorded for reproducibility.

### Feature 5: Database and Request Logging
**Description:** Persist request, routing, model, and sustainability information for dashboards and reporting.

**Suggested MVP Database:** SQLite for local development/demo; PostgreSQL can be adopted for multi-user or deployment needs.

**Minimum Request Record:**
- Request ID.
- Timestamp.
- Prompt or privacy-safe prompt reference, according to configured retention policy.
- Task category and complexity.
- Selected model and provider.
- Router decision and explanation.
- Input/output token counts, if available.
- Response latency and status.
- Energy, carbon, and water estimates, if available.
- Metric source, calculation method, and confidence/data-quality label.

**Requirements:**
- Store records consistently.
- Use a unique request ID.
- Handle failed requests separately from successful requests.
- Support filtering records by date and model.

**Acceptance Criteria:**
- Successful and failed model requests are logged.
- Historical records can be retrieved for report generation.
- Secrets such as API keys are never stored in request logs.

### Feature 6: Dashboard and Analytics
**Description:** Display AI usage and sustainability indicators based on stored records.

**MVP Dashboard Elements:**
- Total AI requests.
- Model usage distribution.
- Total estimated energy.
- Total estimated CO₂e.
- Estimated water use where data is available.
- Average response latency.
- Trends over a selected time period.
- Comparison of model impact and usage.
- Estimated savings against a clearly defined baseline.

**Acceptance Criteria:**
- Dashboard values are calculated from database records.
- Date filtering updates the displayed summaries.
- Charts and cards identify estimates and data gaps clearly.
- Baseline comparisons state which model or policy is being compared.

### Feature 7: ESG Report Generator
**Description:** Generate an ESG-oriented report from recorded data for a selected period.

**Report Sections:**
1. Executive summary.
2. Reporting period and system scope.
3. AI request volume and model distribution.
4. Energy, carbon, and water indicators.
5. Trends and model-level comparisons.
6. Optimization actions and estimated savings.
7. Data sources, assumptions, calculation methodology, and limitations.
8. Missing data and measurement-quality notes.
9. Appendix with aggregated records or audit references.

**Formats:** PDF for presentation; CSV export for raw or aggregated records.

**Requirements:**
- Report is generated from database data, not invented by an LLM.
- The report identifies estimates and measurement limitations.
- User can select a reporting period.
- Report generation returns a downloadable file.

**Acceptance Criteria:**
- A report can be generated for a selected date range.
- Report totals match backend/database aggregations.
- Methodology and limitations are included.
- Empty or incomplete periods are handled clearly.

---

## 4. System Architecture

```text
Browser
  └── HTML / CSS / JavaScript
        └── FastAPI REST Backend
              ├── Chat / Request API
              ├── AI Agent and Model Router
              │     ├── Prompt / Task Analyzer
              │     ├── Model Capability Profiles
              │     ├── Routing Policy
              │     └── Fallback / Escalation
              ├── Model Manager
              │     ├── Local Model Adapter (e.g. Ollama)
              │     └── Hosted LLM Adapter
              ├── Sustainability Tracking Engine
              ├── Database / Request Logger
              ├── Analytics API
              └── ESG Report Generator
```

### Suggested Backend Project Structure

```text
ecogen-insight/
├── frontend/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── backend/
│   ├── main.py
│   ├── api/
│   │   ├── chat.py
│   │   ├── analytics.py
│   │   └── reports.py
│   ├── agent/
│   │   ├── router.py
│   │   ├── analyzer.py
│   │   └── routing_policy.py
│   ├── models/
│   │   ├── manager.py
│   │   ├── base.py
│   │   └── adapters/
│   ├── sustainability/
│   │   ├── estimator.py
│   │   └── methodology.py
│   ├── database/
│   │   ├── connection.py
│   │   ├── schema.py
│   │   └── repository.py
│   ├── reporting/
│   │   └── esg_report.py
│   ├── tests/
│   └── requirements.txt
├── .env.example
├── .gitignore
└── PRD.md
```

---

## 5. API Requirements

### `POST /api/chat`
Submit a prompt, route it, generate a response, and record metrics.

**Example Request:**
```json
{
  "prompt": "Explain photosynthesis in simple terms",
  "session_id": "optional-session-id"
}
```

**Example Response:**
```json
{
  "request_id": "generated-request-id",
  "answer": "Photosynthesis is the process...",
  "selected_model": "model-name",
  "routing_reason": "A simple explanatory task; a lower-impact model met the configured capability threshold.",
  "task_category": "explanation",
  "complexity": "low",
  "metrics": {
    "input_tokens": null,
    "output_tokens": null,
    "latency_ms": 1250,
    "energy_kwh": null,
    "carbon_kg_co2e": null,
    "water_liters": null,
    "data_quality": "not yet available"
  }
}
```

### `GET /api/analytics/summary`
Return aggregated usage and sustainability indicators.

**Query Parameters:**
- `start_date`
- `end_date`

### `GET /api/analytics/models`
Return usage and metrics grouped by model.

### `GET /api/reports/esg`
Generate an ESG report for a selected period.

**Query Parameters:**
- `start_date`
- `end_date`
- `format` (`pdf` or `csv`)

### `GET /api/health`
Return backend health and availability status.

---

## 6. Non-Functional Requirements

### Performance
- Keep the router's decision overhead low compared with model response time.
- Use request timeouts and bounded retries.
- Provide a loading state for long-running model calls.

### Reliability
- Handle provider outages and rate limits.
- Record failures and partial metric availability.
- Avoid duplicate records when retrying the same request, where practical.

### Security and Privacy
- Store provider keys in backend environment variables.
- Never expose keys in browser JavaScript.
- Avoid logging sensitive prompts by default; define retention and masking rules.
- Validate API inputs and limit request sizes.
- Restrict report access if multi-user authentication is added.

### Explainability
- Show selected model and routing reason.
- Document routing policy and metric methodology.
- Identify estimates, assumptions, and missing telemetry.

### Maintainability
- Keep router, model adapters, sustainability calculations, persistence, and reports separate.
- Use configuration-driven model profiles.
- Add automated tests for routing and metric calculations.

---

## 7. Testing and Evaluation

### Router Evaluation
- Prepare a set of representative prompts across task types and complexity levels.
- Compare candidate models on task-specific quality, latency, and available impact metrics.
- Record whether routing meets the required quality threshold.
- Measure router overhead and fallback frequency.

### Sustainability Engine Evaluation
- Unit-test formulas and conversions.
- Test missing, zero, and invalid usage data.
- Validate calculations against documented example inputs.
- Confirm reports clearly label estimates and methodology.

### End-to-End Testing
- Submit prompt → analyze → route → invoke model → calculate/log metrics → display response.
- Generate analytics from saved records.
- Generate PDF/CSV report and verify totals.
- Test model/provider failure paths.

### Demo Success Criteria
- A user can submit a prompt and receive an answer.
- The system explains which model was chosen and why.
- The request is stored with available usage and impact metrics.
- Dashboard aggregates stored requests correctly.
- ESG-style report can be downloaded.
- No environmental metric is presented as measured if it is only an estimate.

---

## 8. Development Plan

### Phase 1 — Backend Foundation
- Create FastAPI app and health endpoint.
- Configure environment variables.
- Add database and request schema.
- Implement a single model adapter.

### Phase 2 — AI Agent and Routing
- Define model capability/impact profiles.
- Implement task and complexity analysis.
- Add routing policy and decision explanations.
- Add fallback handling.
- Test router against a prompt dataset.

### Phase 3 — Sustainability Tracking
- Capture token usage, latency, and provider data.
- Implement documented estimation formulas.
- Persist metric provenance and quality labels.

### Phase 4 — Frontend Integration
- Build plain HTML/CSS/JS chat interface.
- Connect to `/api/chat`.
- Display answer, selected model, reason, and metrics.

### Phase 5 — Analytics and ESG Reporting
- Build summary and model analytics endpoints.
- Add dashboard cards/charts.
- Generate PDF and CSV reports.
- Validate report totals and methodology.

### Phase 6 — Demo Readiness
- Test edge cases and provider failures.
- Prepare benchmark prompts and demo scenarios.
- Document architecture, assumptions, and known limitations.

---

## 9. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Hosted models do not expose actual energy or water per request | Use transparent estimates or mark metrics unavailable; document methodology |
| Small model produces lower-quality answers | Use task-specific quality thresholds, fallback, or escalation |
| Model/API free-tier limits or outages | Add graceful errors, local model option, and configurable provider adapters |
| Carbon estimates vary by location and time | Store carbon-intensity source, timestamp, and assumptions |
| Water footprint is difficult to estimate reliably | Report only when methodology and input data support it |
| Router adds too much latency | Prefer lightweight rules/classifier and measure decision overhead |
| ESG report is mistaken for certified compliance | Label it an ESG-oriented internal report, not a certified regulatory filing |

---

## 10. Key Product Principles

1. **Quality-constrained efficiency:** choose a low-impact model only when it is suitable for the task.
2. **Transparency over false precision:** show estimates and data limitations honestly.
3. **Traceability:** every metric should have a source or calculation method.
4. **Modular design:** providers and models should be replaceable without rewriting the router.
5. **MVP-first delivery:** prioritize working routing, request logging, and a defensible report over complex enterprise features.

---

## 11. Open Decisions

These decisions should be confirmed during implementation:
- Which local and hosted models will be used in the demo?
- Which task categories and complexity levels will the router support first?
- What benchmark dataset or human evaluation will be used to validate answer quality?
- Which environmental estimation method and data sources will be used?
- Will the MVP store full prompts, masked prompts, or metadata only?
- Is SQLite sufficient for the demo, or is PostgreSQL required from the start?
- Which report period and baseline will be used in the hackathon demonstration?
