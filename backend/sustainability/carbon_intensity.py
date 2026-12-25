"""Regional electricity carbon-intensity service with Electricity Maps API integration & SQLite caching.

Key transparency guarantees:
- Never invents live carbon-intensity values.
- Clearly distinguishes live API data, cached data, stale cached data, and unavailable states.
- Electricity Maps API credentials stay strictly server-side.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

from backend.config import Settings
from backend.database.connection import Database


@dataclass(frozen=True)
class GridRegion:
    zone: str
    name: str
    country: str
    continent: str
    lat: float
    lng: float
    provider_hint: str
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Supported electricity grid zones with representative geographic coordinates for map pins.
SUPPORTED_REGIONS: tuple[GridRegion, ...] = (
    GridRegion("DE", "Germany", "Germany", "Europe", 51.1657, 10.4515, "Electricity Maps", "Major EU cloud region (Frankfurt)."),
    GridRegion("FR", "France", "France", "Europe", 46.6034, 1.8883, "Electricity Maps", "High nuclear/renewable grid mix."),
    GridRegion("GB", "Great Britain", "United Kingdom", "Europe", 54.0000, -2.5000, "Electricity Maps", "Major UK cloud region (London)."),
    GridRegion("SE", "Sweden", "Sweden", "Europe", 62.1980, 16.5887, "Electricity Maps", "Nordic hydro/nuclear grid."),
    GridRegion("NO-NO1", "Southern Norway (NO1)", "Norway", "Europe", 59.9139, 10.7522, "Electricity Maps", "Hydro-dominated Nordic grid."),
    GridRegion("NL", "Netherlands", "Netherlands", "Europe", 52.1326, 5.2913, "Electricity Maps", "EU cloud hub (Amsterdam)."),
    GridRegion("ES", "Spain", "Spain", "Europe", 40.4637, -3.7492, "Electricity Maps", "High solar/wind penetration."),
    GridRegion("IT-NO", "Northern Italy", "Italy", "Europe", 45.4642, 9.1900, "Electricity Maps", "Milan cloud region."),
    GridRegion("PL", "Poland", "Poland", "Europe", 52.0693, 19.4803, "Electricity Maps", "Higher fossil share historically."),
    GridRegion("US-CAL-CISO", "California (CAISO)", "United States", "North America", 36.7783, -119.4179, "Electricity Maps", "High daytime solar generation."),
    GridRegion("US-MIDA-PJM", "US Mid-Atlantic (PJM)", "United States", "North America", 39.0438, -77.4874, "Electricity Maps", "Major data-center corridor (Northern Virginia)."),
    GridRegion("US-TEX-ERCO", "Texas (ERCOT)", "United States", "North America", 31.9686, -99.9018, "Electricity Maps", "Large wind/gas grid."),
    GridRegion("CA-QC", "Quebec", "Canada", "North America", 52.9399, -73.5491, "Electricity Maps", "Hydro-dominated Canadian grid."),
    GridRegion("IN-NO", "Northern India", "India", "Asia", 28.6139, 77.2090, "Electricity Maps", "New Delhi / North India grid zone."),
    GridRegion("IN-WE", "Western India", "India", "Asia", 19.0760, 72.8777, "Electricity Maps", "Mumbai / Western India cloud hub."),
    GridRegion("JP-TK", "Japan (Tokyo)", "Japan", "Asia", 35.6762, 139.6503, "Electricity Maps", "Tokyo metropolitan grid."),
    GridRegion("SG", "Singapore", "Singapore", "Asia", 1.3521, 103.8198, "Electricity Maps", "Southeast Asia cloud hub."),
    GridRegion("AU-NSW", "Australia (NSW)", "Australia", "Oceania", -33.8688, 151.2093, "Electricity Maps", "Sydney cloud region."),
    GridRegion("BR-CS", "Brazil (Central-South)", "Brazil", "South America", -23.5505, -46.6333, "Electricity Maps", "Hydro-rich São Paulo grid."),
)

REGION_MAP: dict[str, GridRegion] = {r.zone: r for r in SUPPORTED_REGIONS}

LOW_THRESHOLD_GCO2 = 150.0
MEDIUM_THRESHOLD_GCO2 = 350.0


def classify_intensity(value_gco2_kwh: float | None) -> str:
    """Classify carbon intensity into low / medium / high / unavailable."""
    if value_gco2_kwh is None:
        return "unavailable"
    if value_gco2_kwh < LOW_THRESHOLD_GCO2:
        return "low"
    if value_gco2_kwh <= MEDIUM_THRESHOLD_GCO2:
        return "medium"
    return "high"


def calculate_emissions(energy_kwh: float, carbon_intensity_gco2_kwh: float) -> dict[str, float]:
    """Calculate CO2e in grams and kg from energy (kWh) and grid intensity (gCO2e/kWh)."""
    if energy_kwh < 0 or carbon_intensity_gco2_kwh < 0:
        raise ValueError("Energy and carbon intensity must be non-negative.")
    co2e_grams = round(energy_kwh * carbon_intensity_gco2_kwh, 6)
    co2e_kg = round(co2e_grams / 1000.0, 9)
    return {"co2e_grams": co2e_grams, "co2e_kg": co2e_kg}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


class CarbonIntensityService:
    """Fetches, caches, and serves regional electricity carbon intensity data."""

    def __init__(self, settings: Settings, db: Database, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.db = db
        self._transport = transport
        self._memory_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def list_regions(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in SUPPORTED_REGIONS]

    def get_region_meta(self, zone: str) -> GridRegion | None:
        return REGION_MAP.get(zone.strip().upper())

    def _read_db_cache(self, zone: str) -> dict[str, Any] | None:
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT * FROM carbon_intensity_cache WHERE zone = ?",
                (zone,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            if not self.db._is_memory:
                conn.close()

    def _write_db_cache(self, record: dict[str, Any]) -> None:
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO carbon_intensity_cache (
                    zone, carbon_intensity_gco2_kwh, units, source,
                    is_estimated, is_live, data_timestamp, fetched_at, status, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(zone) DO UPDATE SET
                    carbon_intensity_gco2_kwh = excluded.carbon_intensity_gco2_kwh,
                    units = excluded.units,
                    source = excluded.source,
                    is_estimated = excluded.is_estimated,
                    is_live = excluded.is_live,
                    data_timestamp = excluded.data_timestamp,
                    fetched_at = excluded.fetched_at,
                    status = excluded.status,
                    error_message = excluded.error_message
                """,
                (
                    record["zone"],
                    record.get("carbon_intensity_gco2_kwh"),
                    record.get("units", "gCO2e/kWh"),
                    record.get("source", "Electricity Maps API"),
                    1 if record.get("is_estimated") else 0,
                    1 if record.get("is_live") else 0,
                    record.get("data_timestamp"),
                    record["fetched_at"],
                    record["status"],
                    record.get("error_message"),
                ),
            )
            conn.commit()
        finally:
            if not self.db._is_memory:
                conn.close()

    def _is_fresh(self, fetched_at_iso: str | None) -> bool:
        dt = _parse_iso(fetched_at_iso)
        if dt is None:
            return False
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        return age < max(30, self.settings.carbon_intensity_cache_ttl_seconds)

    def _build_payload(
        self,
        region: GridRegion,
        *,
        value: float | None,
        source: str,
        is_estimated: bool,
        is_live: bool,
        data_timestamp: str | None,
        fetched_at: str | None,
        status: str,
        cached: bool,
        stale: bool = False,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        return {
            **region.to_dict(),
            "carbon_intensity_gco2_kwh": round(value, 2) if value is not None else None,
            "units": "gCO2e/kWh",
            "level": classify_intensity(value),
            "source": source,
            "is_estimated": is_estimated,
            "is_live": is_live,
            "data_timestamp": data_timestamp,
            "fetched_at": fetched_at,
            "status": status,  # "live" | "cached" | "stale_cache" | "unavailable" | "error" | "rate_limited"
            "cached": cached,
            "stale": stale,
            "error_message": error_message,
        }

    async def get_region_intensity(self, zone: str, force_refresh: bool = False) -> dict[str, Any]:
        """Fetch carbon intensity for a supported grid zone.

        Returns 'unavailable' honestly when ELECTRICITY_MAPS_API_KEY is not configured
        and no cached entry exists. Never fabricates live carbon-intensity numbers.
        """
        norm_zone = zone.strip().upper()
        region = REGION_MAP.get(norm_zone)
        if region is None:
            raise KeyError(f"Unsupported grid zone '{norm_zone}'.")

        ttl = max(30, self.settings.carbon_intensity_cache_ttl_seconds)

        # 1. Check in-memory cache
        if not force_refresh and norm_zone in self._memory_cache:
            exp, cached_payload = self._memory_cache[norm_zone]
            if time.time() < exp:
                return {**cached_payload, "cached": True}

        # 2. Check persistent SQLite cache
        db_row = self._read_db_cache(norm_zone)
        if not force_refresh and db_row and db_row.get("carbon_intensity_gco2_kwh") is not None:
            if self._is_fresh(db_row.get("fetched_at")):
                payload = self._build_payload(
                    region,
                    value=db_row["carbon_intensity_gco2_kwh"],
                    source=db_row["source"],
                    is_estimated=bool(db_row["is_estimated"]),
                    is_live=bool(db_row["is_live"]),
                    data_timestamp=db_row.get("data_timestamp"),
                    fetched_at=db_row.get("fetched_at"),
                    status="cached",
                    cached=True,
                    stale=False,
                )
                self._memory_cache[norm_zone] = (time.time() + ttl, payload)
                return payload

        # 3. No Electricity Maps key -> never invent live data
        api_key = self.settings.electricity_maps_api_key
        if not api_key:
            if db_row and db_row.get("carbon_intensity_gco2_kwh") is not None:
                return self._build_payload(
                    region,
                    value=db_row["carbon_intensity_gco2_kwh"],
                    source=db_row["source"],
                    is_estimated=bool(db_row["is_estimated"]),
                    is_live=False,
                    data_timestamp=db_row.get("data_timestamp"),
                    fetched_at=db_row.get("fetched_at"),
                    status="stale_cache",
                    cached=True,
                    stale=True,
                    error_message="ELECTRICITY_MAPS_API_KEY not configured; showing previously cached value.",
                )
            return self._build_payload(
                region,
                value=None,
                source="Not available (ELECTRICITY_MAPS_API_KEY not configured)",
                is_estimated=False,
                is_live=False,
                data_timestamp=None,
                fetched_at=None,
                status="unavailable",
                cached=False,
                stale=False,
                error_message="Configure ELECTRICITY_MAPS_API_KEY in backend .env to enable live regional carbon intensity.",
            )

        # 4. Call Electricity Maps API server-side
        url = f"{self.settings.electricity_maps_base_url}/v3/carbon-intensity/latest"
        headers = {"auth-token": api_key}
        fetched_at = _utc_now_iso()
        err_status = "error"
        err_msg = "Unable to retrieve data from Electricity Maps API."

        try:
            async with httpx.AsyncClient(
                timeout=self.settings.carbon_intensity_timeout_seconds,
                transport=self._transport,
            ) as client:
                resp = await client.get(url, params={"zone": norm_zone}, headers=headers)

            if resp.status_code == 429:
                err_status = "rate_limited"
                err_msg = "Electricity Maps API rate limit reached. Please retry later."
            elif resp.status_code == 401 or resp.status_code == 403:
                err_status = "error"
                err_msg = "Electricity Maps API rejected the server credentials or zone access."
            elif resp.status_code == 404:
                err_status = "unavailable"
                err_msg = f"Zone '{norm_zone}' is not available from the configured Electricity Maps API plan."
            elif resp.status_code >= 400:
                err_status = "error"
                err_msg = f"Electricity Maps API returned HTTP {resp.status_code}."
            else:
                data = resp.json() if resp.content else {}
                ci_val = data.get("carbonIntensity")
                if not isinstance(ci_val, (int, float)):
                    err_status = "unavailable"
                    err_msg = "Electricity Maps response did not include a numeric carbonIntensity value."
                else:
                    is_est = bool(data.get("isEstimated", False))
                    data_ts = data.get("datetime")
                    source = "Electricity Maps API (estimated)" if is_est else "Electricity Maps API"
                    record = {
                        "zone": norm_zone,
                        "carbon_intensity_gco2_kwh": float(ci_val),
                        "units": "gCO2e/kWh",
                        "source": source,
                        "is_estimated": is_est,
                        "is_live": True,
                        "data_timestamp": data_ts,
                        "fetched_at": fetched_at,
                        "status": "live",
                        "error_message": None,
                    }
                    self._write_db_cache(record)
                    payload = self._build_payload(
                        region,
                        value=float(ci_val),
                        source=source,
                        is_estimated=is_est,
                        is_live=True,
                        data_timestamp=data_ts,
                        fetched_at=fetched_at,
                        status="live",
                        cached=False,
                        stale=False,
                    )
                    self._memory_cache[norm_zone] = (time.time() + ttl, payload)
                    return payload
        except httpx.TimeoutException:
            err_status = "error"
            err_msg = "Electricity Maps API request timed out."
        except json.JSONDecodeError:
            err_status = "error"
            err_msg = "Electricity Maps API returned invalid JSON."
        except Exception:
            err_status = "error"
            err_msg = "Failed to connect to Electricity Maps API."

        # 5. API failed: fall back transparently to stale cache if available, otherwise unavailable
        if db_row and db_row.get("carbon_intensity_gco2_kwh") is not None:
            return self._build_payload(
                region,
                value=db_row["carbon_intensity_gco2_kwh"],
                source=db_row["source"],
                is_estimated=bool(db_row["is_estimated"]),
                is_live=False,
                data_timestamp=db_row.get("data_timestamp"),
                fetched_at=db_row.get("fetched_at"),
                status="stale_cache",
                cached=True,
                stale=True,
                error_message=err_msg,
            )

        return self._build_payload(
            region,
            value=None,
            source="Electricity Maps API (unavailable)",
            is_estimated=False,
            is_live=False,
            data_timestamp=None,
            fetched_at=fetched_at,
            status=err_status,
            cached=False,
            stale=False,
            error_message=err_msg,
        )

    async def get_map_data(self) -> dict[str, Any]:
        """Return all supported regions enriched with cached or live carbon intensity."""
        regions_out: list[dict[str, Any]] = []
        live_count = 0
        unavailable_count = 0
        for region in SUPPORTED_REGIONS:
            entry = await self.get_region_intensity(region.zone)
            regions_out.append(entry)
            if entry["carbon_intensity_gco2_kwh"] is not None:
                live_count += 1
            else:
                unavailable_count += 1

        return {
            "regions": regions_out,
            "summary": {
                "total_regions": len(regions_out),
                "with_data": live_count,
                "unavailable": unavailable_count,
                "electricity_maps_configured": bool(self.settings.electricity_maps_api_key),
                "google_maps_configured": bool(self.settings.google_maps_api_key),
                "default_execution_region": self.settings.default_execution_region or None,
                "global_fallback_gco2_kwh": round(self.settings.grid_carbon_intensity_kg_per_kwh * 1000.0, 2),
                "global_fallback_source": self.settings.grid_carbon_intensity_source,
            },
            "thresholds_gco2_kwh": {
                "low_max": LOW_THRESHOLD_GCO2,
                "medium_max": MEDIUM_THRESHOLD_GCO2,
            },
            "note": (
                "Selected map regions represent estimation/scenario regions unless actual hosted "
                "AI provider execution region telemetry is verified."
            ),
            # Only the browser-restricted Google Maps JS key is shared with the frontend;
            # ELECTRICITY_MAPS_API_KEY is NEVER included here.
            "google_maps_api_key": self.settings.google_maps_api_key or None,
        }

    async def compare_regions(self, zones: list[str], energy_kwh: float) -> dict[str, Any]:
        """Compare 2+ supported grid regions for the same AI energy workload."""
        cleaned: list[str] = []
        for z in zones:
            norm = z.strip().upper()
            if norm and norm not in cleaned:
                cleaned.append(norm)
        if len(cleaned) < 2:
            raise ValueError("Provide at least two distinct supported grid zones to compare.")

        items: list[dict[str, Any]] = []
        for z in cleaned:
            data = await self.get_region_intensity(z)
            ci = data["carbon_intensity_gco2_kwh"]
            est = calculate_emissions(energy_kwh, ci) if ci is not None else None
            items.append(
                {
                    "zone": data["zone"],
                    "name": data["name"],
                    "country": data["country"],
                    "carbon_intensity_gco2_kwh": ci,
                    "units": data["units"],
                    "level": data["level"],
                    "source": data["source"],
                    "status": data["status"],
                    "is_live": data["is_live"],
                    "stale": data["stale"],
                    "data_timestamp": data["data_timestamp"],
                    "estimated_co2e_grams": est["co2e_grams"] if est else None,
                    "estimated_co2e_kg": est["co2e_kg"] if est else None,
                    "error_message": data["error_message"],
                }
            )

        with_data = [i for i in items if i["carbon_intensity_gco2_kwh"] is not None]
        comparison_summary: dict[str, Any] | None = None
        if len(with_data) >= 2:
            lowest = min(with_data, key=lambda x: x["carbon_intensity_gco2_kwh"])
            highest = max(with_data, key=lambda x: x["carbon_intensity_gco2_kwh"])
            diff_ci = round(highest["carbon_intensity_gco2_kwh"] - lowest["carbon_intensity_gco2_kwh"], 2)
            rel_pct = (
                round((diff_ci / highest["carbon_intensity_gco2_kwh"]) * 100.0, 2)
                if highest["carbon_intensity_gco2_kwh"] > 0
                else 0.0
            )
            diff_grams = round(highest["estimated_co2e_grams"] - lowest["estimated_co2e_grams"], 6)
            comparison_summary = {
                "lowest_zone": lowest["zone"],
                "highest_zone": highest["zone"],
                "intensity_difference_gco2_kwh": diff_ci,
                "relative_difference_pct": rel_pct,
                "estimated_emissions_difference_grams": diff_grams,
            }

        return {
            "energy_kwh": energy_kwh,
            "regions": items,
            "comparison_summary": comparison_summary,
            "disclaimer": (
                "Scenario comparison only. Changing the selected region does not physically move "
                "a hosted AI workload unless the provider supports verified regional placement."
            ),
        }
