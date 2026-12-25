# Regional Carbon Intensity Map — Setup & Methodology

This document describes how EcoGen Insight's **Regional Carbon Intensity Map** integrates into the existing FastAPI + SQLite + vanilla HTML/CSS/JS architecture.

## 1. Architecture Fit

- **Backend service:** `backend/sustainability/carbon_intensity.py` (`CarbonIntensityService`) wraps the Electricity Maps API (`/v3/carbon-intensity/latest`) with in-memory + SQLite caching (`carbon_intensity_cache` table).
- **Existing estimator reuse:** `backend/sustainability/estimator.py` accepts an optional `carbon_intensity_kg_per_kwh_override` so both regional estimates and chat requests share one calculation path.
- **API routes:** `backend/api/carbon_intensity.py` exposes:
  - `GET /api/carbon-intensity/regions`
  - `GET /api/carbon-intensity/region/{zone}`
  - `GET /api/carbon-intensity/map`
  - `GET /api/carbon-intensity/estimate?zone=&energy_kwh=&compare_zone=`
  - `GET /api/carbon-intensity/compare?zones=FR,DE,IN-NO&energy_kwh=0.05`
- **Chat integration:** `POST /api/chat` accepts an optional `execution_region`, persists `execution_region`, `region_label_type`, `carbon_intensity_gco2_kwh`, and `carbon_intensity_source` in SQLite (via safe additive schema migration in `backend/database/connection.py`).
- **Frontend:** `frontend/carbon-map.js` adds a **Carbon Map** tab inside the existing EcoGen Insight sidebar with dynamic Google Maps JavaScript API loading and an honest regional tile fallback when no Google Maps key is configured.

## 2. API Key Configuration

Add these variables to your server `.env` file (do **not** commit real keys to `.env.example` or Git):

```env
# Server-side ONLY — never exposed to browser JavaScript
ELECTRICITY_MAPS_API_KEY=your_electricity_maps_key
ELECTRICITY_MAPS_BASE_URL=https://api.electricitymap.org
CARBON_INTENSITY_CACHE_TTL_SECONDS=900
CARBON_INTENSITY_TIMEOUT_SECONDS=10
DEFAULT_EXECUTION_REGION=

# Browser-restricted key (restrict by HTTP referrer & Maps JavaScript API in Google Cloud Console)
GOOGLE_MAPS_API_KEY=your_google_maps_js_key
```

### Security Notes
- `ELECTRICITY_MAPS_API_KEY` is used strictly server-side inside `CarbonIntensityService` and is never serialized in any API response.
- Restrict `GOOGLE_MAPS_API_KEY` in Google Cloud Console to your allowed origins (e.g., `http://127.0.0.1:8000/*`) and only the **Maps JavaScript API**.
- Carbon-intensity endpoints include a lightweight per-IP rate limit (60 requests / minute).

## 3. Methodology & Formulas

```text
CO₂e (grams) = Energy (kWh) × Carbon Intensity (gCO₂e/kWh)
CO₂e (kg)    = CO₂e (grams) / 1000
```

Intensity thresholds used for map markers and badges:
- **Low:** `< 150 gCO₂e/kWh` (green)
- **Medium:** `150 – 350 gCO₂e/kWh` (amber)
- **High:** `> 350 gCO₂e/kWh` (red)
- **Unavailable:** missing API key, unsupported zone, or upstream error without cache (gray)

## 4. Data Provenance & Limitations

- **No fake live data:** When `ELECTRICITY_MAPS_API_KEY` is missing or an upstream request fails with no cache, the system returns `status: "unavailable"` and `carbon_intensity_gco2_kwh: null` rather than inventing live values.
- **Stale cache fallback:** When an upstream refresh fails after a prior successful fetch, the previously cached value is returned with `status: "stale_cache"` and `stale: true`.
- **Scenario disclaimer:** A user's selected map region is treated as a **scenario / estimation region** (`region_label_type: "scenario_estimation"`), **not** as the verified physical data-center location of a hosted AI model. Changing the selected region in the UI does not physically move hosted model workloads.
