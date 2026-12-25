"""Repository methods for persisting and aggregating request & sustainability records."""

from __future__ import annotations

import json
from typing import Any

from .connection import Database


def _date_bounds(start_date: str | None, end_date: str | None) -> tuple[str | None, str | None]:
    """Normalize YYYY-MM-DD bounds to inclusive ISO timestamp range."""
    start_iso = f"{start_date}T00:00:00" if start_date and len(start_date) == 10 else start_date
    end_iso = f"{end_date}T23:59:59.999999" if end_date and len(end_date) == 10 else end_date
    return start_iso, end_iso


class RequestRepository:
    def __init__(self, db: Database):
        self.db = db

    def save_request(self, record: dict[str, Any]) -> None:
        routing_metadata = record.get("routing_metadata")
        routing_metadata_json = (
            json.dumps(routing_metadata) if routing_metadata is not None else record.get("routing_metadata_json")
        )

        sql = """
        INSERT INTO requests (
            request_id, session_id, timestamp, prompt_ref, prompt_storage_mode, prompt_chars,
            task_category, complexity, routing_policy, selected_model, provider,
            routing_reason, routing_metadata_json, fallback_used, router_overhead_ms,
            input_tokens, output_tokens, token_source, latency_ms, status, error_message,
            energy_kwh, carbon_kg_co2e, water_liters, estimated_cost_usd,
            baseline_model, baseline_energy_kwh, baseline_carbon_kg_co2e, baseline_water_liters,
            metric_source, calculation_method, methodology_version, data_quality, is_simulated,
            execution_region, region_label_type, carbon_intensity_gco2_kwh, carbon_intensity_source,
            organisation
        ) VALUES (
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?
        )
        """
        params = (
            record["request_id"],
            record.get("session_id"),
            record["timestamp"],
            record.get("prompt_ref"),
            record.get("prompt_storage_mode", "redacted"),
            int(record.get("prompt_chars", 0)),
            record["task_category"],
            record["complexity"],
            record.get("routing_policy", "balanced"),
            record["selected_model"],
            record["provider"],
            record["routing_reason"],
            routing_metadata_json,
            1 if record.get("fallback_used") else 0,
            record.get("router_overhead_ms"),
            record.get("input_tokens"),
            record.get("output_tokens"),
            record.get("token_source", "unavailable"),
            record.get("latency_ms"),
            record["status"],
            record.get("error_message"),
            record.get("energy_kwh"),
            record.get("carbon_kg_co2e"),
            record.get("water_liters"),
            record.get("estimated_cost_usd"),
            record.get("baseline_model"),
            record.get("baseline_energy_kwh"),
            record.get("baseline_carbon_kg_co2e"),
            record.get("baseline_water_liters"),
            record.get("metric_source", "unavailable"),
            record.get("calculation_method", "unavailable"),
            record.get("methodology_version", "v1.0.0"),
            record.get("data_quality", "unavailable"),
            1 if record.get("is_simulated") else 0,
            record.get("execution_region"),
            record.get("region_label_type"),
            record.get("carbon_intensity_gco2_kwh"),
            record.get("carbon_intensity_source"),
            record.get("organisation") or "Allianz",
        )
        conn = self.db.connect()
        try:
            conn.execute(sql, params)
            conn.commit()
        finally:
            if not self.db._is_memory:
                conn.close()

    def _build_where(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        model: str | None = None,
        status: str | None = None,
        organisation: str | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        start_iso, end_iso = _date_bounds(start_date, end_date)
        if organisation:
            clauses.append("organisation = ?")
            params.append(organisation)
        if start_iso:
            clauses.append("timestamp >= ?")
            params.append(start_iso)
        if end_iso:
            clauses.append("timestamp <= ?")
            params.append(end_iso)
        if model:
            clauses.append("selected_model = ?")
            params.append(model)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where_sql, params

    def list_requests(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        model: str | None = None,
        status: str | None = None,
        limit: int = 100,
        organisation: str | None = None,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._build_where(start_date, end_date, model, status, organisation)
        sql = f"""
        SELECT * FROM requests
        {where_sql}
        ORDER BY timestamp DESC
        LIMIT ?
        """
        params.append(max(1, min(limit, 1000)))
        conn = self.db.connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]
        finally:
            if not self.db._is_memory:
                conn.close()

    def get_summary(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        organisation: str | None = None,
    ) -> dict[str, Any]:
        where_sql, params = self._build_where(start_date, end_date, organisation=organisation)
        agg_sql = f"""
        SELECT
            COUNT(*) AS total_requests,
            SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS successful_requests,
            SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) AS failed_requests,
            SUM(CASE WHEN fallback_used = 1 THEN 1 ELSE 0 END) AS fallback_requests,
            SUM(CASE WHEN is_simulated = 1 THEN 1 ELSE 0 END) AS simulated_requests,
            SUM(COALESCE(input_tokens, 0)) AS total_input_tokens,
            SUM(COALESCE(output_tokens, 0)) AS total_output_tokens,
            COUNT(energy_kwh) AS energy_record_count,
            SUM(energy_kwh) AS total_energy_kwh,
            COUNT(carbon_kg_co2e) AS carbon_record_count,
            SUM(carbon_kg_co2e) AS total_carbon_kg_co2e,
            COUNT(water_liters) AS water_record_count,
            SUM(water_liters) AS total_water_liters,
            SUM(estimated_cost_usd) AS total_estimated_cost_usd,
            AVG(CASE WHEN status = 'success' THEN latency_ms END) AS avg_latency_ms,
            AVG(router_overhead_ms) AS avg_router_overhead_ms,
            SUM(baseline_energy_kwh) AS total_baseline_energy_kwh,
            SUM(baseline_carbon_kg_co2e) AS total_baseline_carbon_kg_co2e,
            SUM(baseline_water_liters) AS total_baseline_water_liters
        FROM requests
        {where_sql}
        """

        trends_sql = f"""
        SELECT
            substr(timestamp, 1, 10) AS date,
            COUNT(*) AS requests,
            SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS successful_requests,
            SUM(energy_kwh) AS energy_kwh,
            SUM(carbon_kg_co2e) AS carbon_kg_co2e,
            SUM(water_liters) AS water_liters,
            AVG(CASE WHEN status = 'success' THEN latency_ms END) AS avg_latency_ms
        FROM requests
        {where_sql}
        GROUP BY substr(timestamp, 1, 10)
        ORDER BY date ASC
        """

        quality_sql = f"""
        SELECT data_quality, COUNT(*) AS count
        FROM requests
        {where_sql}
        GROUP BY data_quality
        ORDER BY count DESC
        """

        task_sql = f"""
        SELECT task_category, complexity, COUNT(*) AS count
        FROM requests
        {where_sql}
        GROUP BY task_category, complexity
        ORDER BY count DESC
        """

        conn = self.db.connect()
        try:
            agg = dict(conn.execute(agg_sql, params).fetchone())
            trends = [dict(r) for r in conn.execute(trends_sql, params).fetchall()]
            quality_breakdown = [dict(r) for r in conn.execute(quality_sql, params).fetchall()]
            task_breakdown = [dict(r) for r in conn.execute(task_sql, params).fetchall()]
        finally:
            if not self.db._is_memory:
                conn.close()

        total_energy = agg["total_energy_kwh"]
        total_carbon = agg["total_carbon_kg_co2e"]
        total_water = agg["total_water_liters"]
        base_energy = agg["total_baseline_energy_kwh"]
        base_carbon = agg["total_baseline_carbon_kg_co2e"]
        base_water = agg["total_baseline_water_liters"]

        energy_saved = (base_energy - total_energy) if (base_energy is not None and total_energy is not None) else None
        carbon_saved = (base_carbon - total_carbon) if (base_carbon is not None and total_carbon is not None) else None
        water_saved = (base_water - total_water) if (base_water is not None and total_water is not None) else None
        carbon_saved_pct = (
            round((carbon_saved / base_carbon) * 100.0, 2)
            if (carbon_saved is not None and base_carbon and base_carbon > 0)
            else None
        )

        return {
            "total_requests": agg["total_requests"] or 0,
            "successful_requests": agg["successful_requests"] or 0,
            "failed_requests": agg["failed_requests"] or 0,
            "fallback_requests": agg["fallback_requests"] or 0,
            "simulated_requests": agg["simulated_requests"] or 0,
            "total_input_tokens": agg["total_input_tokens"] or 0,
            "total_output_tokens": agg["total_output_tokens"] or 0,
            "energy_record_count": agg["energy_record_count"] or 0,
            "carbon_record_count": agg["carbon_record_count"] or 0,
            "water_record_count": agg["water_record_count"] or 0,
            "total_energy_kwh": round(total_energy, 8) if total_energy is not None else None,
            "total_carbon_kg_co2e": round(total_carbon, 8) if total_carbon is not None else None,
            "total_water_liters": round(total_water, 6) if total_water is not None else None,
            "total_estimated_cost_usd": round(agg["total_estimated_cost_usd"], 6)
            if agg["total_estimated_cost_usd"] is not None
            else None,
            "avg_latency_ms": round(agg["avg_latency_ms"], 1) if agg["avg_latency_ms"] is not None else None,
            "avg_router_overhead_ms": round(agg["avg_router_overhead_ms"], 2)
            if agg["avg_router_overhead_ms"] is not None
            else None,
            "baseline_energy_kwh": round(base_energy, 8) if base_energy is not None else None,
            "baseline_carbon_kg_co2e": round(base_carbon, 8) if base_carbon is not None else None,
            "baseline_water_liters": round(base_water, 6) if base_water is not None else None,
            "energy_saved_kwh": round(energy_saved, 8) if energy_saved is not None else None,
            "carbon_saved_kg_co2e": round(carbon_saved, 8) if carbon_saved is not None else None,
            "water_saved_liters": round(water_saved, 6) if water_saved is not None else None,
            "carbon_saved_pct": carbon_saved_pct,
            "trends": trends,
            "data_quality_breakdown": quality_breakdown,
            "task_breakdown": task_breakdown,
        }

    def get_model_breakdown(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        organisation: str | None = None,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._build_where(start_date, end_date, organisation=organisation)
        sql = f"""
        SELECT
            selected_model AS model_id,
            provider,
            COUNT(*) AS requests,
            SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS successful_requests,
            SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) AS failed_requests,
            SUM(COALESCE(input_tokens, 0)) AS input_tokens,
            SUM(COALESCE(output_tokens, 0)) AS output_tokens,
            SUM(energy_kwh) AS total_energy_kwh,
            SUM(carbon_kg_co2e) AS total_carbon_kg_co2e,
            SUM(water_liters) AS total_water_liters,
            SUM(estimated_cost_usd) AS total_estimated_cost_usd,
            AVG(CASE WHEN status = 'success' THEN latency_ms END) AS avg_latency_ms,
            SUM(CASE WHEN is_simulated = 1 THEN 1 ELSE 0 END) AS simulated_requests
        FROM requests
        {where_sql}
        GROUP BY selected_model, provider
        ORDER BY requests DESC, model_id ASC
        """
        conn = self.db.connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            result = []
            for row in rows:
                d = dict(row)
                total = d["requests"] or 0
                ok = d["successful_requests"] or 0
                d["success_rate_pct"] = round((ok / total) * 100.0, 1) if total > 0 else 0.0
                d["total_energy_kwh"] = round(d["total_energy_kwh"], 8) if d["total_energy_kwh"] is not None else None
                d["total_carbon_kg_co2e"] = (
                    round(d["total_carbon_kg_co2e"], 8) if d["total_carbon_kg_co2e"] is not None else None
                )
                d["total_water_liters"] = (
                    round(d["total_water_liters"], 6) if d["total_water_liters"] is not None else None
                )
                d["total_estimated_cost_usd"] = (
                    round(d["total_estimated_cost_usd"], 6) if d["total_estimated_cost_usd"] is not None else None
                )
                d["avg_latency_ms"] = round(d["avg_latency_ms"], 1) if d["avg_latency_ms"] is not None else None
                result.append(d)
            return result
        finally:
            if not self.db._is_memory:
                conn.close()
