"""Deterministic ESG report generator (PDF via ReportLab and CSV export).

All figures come strictly from SQLite records; no numbers are invented by an LLM.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.config import Settings
from backend.sustainability.methodology import build_methodology_summary


def _fmt_num(val: float | int | None, decimals: int = 6, suffix: str = "") -> str:
    if val is None:
        return "Unavailable"
    if isinstance(val, int):
        return f"{val:,}{suffix}"
    return f"{val:,.{decimals}f}{suffix}"


def _build_optimization_actions(summary: dict[str, Any], models: list[dict[str, Any]]) -> list[str]:
    actions: list[str] = []
    total = summary.get("total_requests", 0)
    if total == 0:
        return [
            "No AI requests were recorded in this reporting period. Begin routing traffic through EcoGen Insight to collect baseline metrics."
        ]

    saved_pct = summary.get("carbon_saved_pct")
    if saved_pct is not None and saved_pct > 0:
        actions.append(
            f"Quality-constrained routing achieved an estimated {saved_pct:.1f}% reduction in CO₂e "
            f"compared with routing all requests to the configured baseline model."
        )
    elif saved_pct is not None:
        actions.append(
            "Current routing is tracking close to the baseline model; review task complexity thresholds "
            "or enable smaller local models for low-complexity queries."
        )

    if summary.get("failed_requests", 0) > 0:
        actions.append(
            f"Investigate {summary['failed_requests']} failed request(s) to reduce wasted retries and improve provider reliability."
        )

    if models:
        heaviest = max(models, key=lambda m: (m.get("total_carbon_kg_co2e") or 0.0))
        if (heaviest.get("total_carbon_kg_co2e") or 0.0) > 0:
            actions.append(
                f"Largest estimated footprint came from '{heaviest['model_id']}' "
                f"({_fmt_num(heaviest.get('total_carbon_kg_co2e'), 6, ' kg CO₂e')}). "
                "Consider tightening escalation criteria or caching repeated prompts."
            )

    if summary.get("simulated_requests", 0) > 0:
        actions.append(
            f"{summary['simulated_requests']} of {total} request(s) used demo simulation mode. "
            "Connect live provider APIs or local Ollama for operational reporting."
        )

    actions.append(
        "Replace global-average grid carbon intensity with region-specific, time-aware grid factors "
        "once data-center deployment regions are known."
    )
    return actions


def generate_esg_csv(
    records: list[dict[str, Any]],
    assessments: list[dict[str, Any]] | None = None,
) -> bytes:
    """Export raw request & sustainability records (plus optional assessments/strategies) as UTF-8 CSV."""
    output = io.StringIO()
    columns = [
        "request_id",
        "organisation",
        "timestamp",
        "session_id",
        "task_category",
        "complexity",
        "routing_policy",
        "selected_model",
        "provider",
        "fallback_used",
        "router_overhead_ms",
        "input_tokens",
        "output_tokens",
        "token_source",
        "latency_ms",
        "status",
        "energy_kwh",
        "carbon_kg_co2e",
        "water_liters",
        "estimated_cost_usd",
        "baseline_model",
        "baseline_energy_kwh",
        "baseline_carbon_kg_co2e",
        "baseline_water_liters",
        "execution_region",
        "carbon_intensity_gco2_kwh",
        "metric_source",
        "calculation_method",
        "methodology_version",
        "data_quality",
        "is_simulated",
        "routing_reason",
        "error_message",
    ]
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in records:
        writer.writerow({k: row.get(k, "") if row.get(k) is not None else "" for k in columns})

    if assessments:
        output.write("\n# AI Application Assessments & Recommended Strategies (estimated)\n")
        a_cols = [
            "assessment_id",
            "organisation",
            "app_name",
            "model_size",
            "requests_per_day",
            "region",
            "yearly_energy_kwh",
            "yearly_co2e_kg",
            "yearly_water_liters",
            "yearly_cost_usd",
            "top_strategy",
            "top_strategy_co2e_saved_kg",
        ]
        aw = csv.DictWriter(output, fieldnames=a_cols)
        aw.writeheader()
        for a in assessments:
            strats = a.get("strategies") or []
            top = max(strats, key=lambda s: s.get("estimated_yearly_co2e_saved_kg") or 0.0) if strats else {}
            aw.writerow(
                {
                    "assessment_id": a.get("assessment_id", ""),
                    "organisation": a.get("organisation", ""),
                    "app_name": a.get("app_name", ""),
                    "model_size": a.get("model_size", ""),
                    "requests_per_day": a.get("requests_per_day", ""),
                    "region": a.get("region") or "global_default",
                    "yearly_energy_kwh": a.get("yearly_energy_kwh", ""),
                    "yearly_co2e_kg": a.get("yearly_co2e_kg", ""),
                    "yearly_water_liters": a.get("yearly_water_liters", ""),
                    "yearly_cost_usd": a.get("yearly_cost_usd", ""),
                    "top_strategy": top.get("title", ""),
                    "top_strategy_co2e_saved_kg": top.get("estimated_yearly_co2e_saved_kg", ""),
                }
            )
    return output.getvalue().encode("utf-8")


def generate_esg_pdf(
    *,
    summary: dict[str, Any],
    models: list[dict[str, Any]],
    records: list[dict[str, Any]],
    start_date: str | None,
    end_date: str | None,
    settings: Settings,
    organisation: str | None = None,
    assessments: list[dict[str, Any]] | None = None,
    target_info: dict[str, Any] | None = None,
) -> bytes:
    """Generate a structured 9-section ESG-oriented PDF report."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title="EcoGen Insight ESG Report",
    )

    styles = getSampleStyleSheet()
    emerald = colors.HexColor("#14532D")
    teal = colors.HexColor("#0F766E")
    slate_bg = colors.HexColor("#F0FDF4")
    border_clr = colors.HexColor("#CBD5E1")
    text_dark = colors.HexColor("#1E293B")
    muted = colors.HexColor("#475569")

    h1 = ParagraphStyle("EcoH1", parent=styles["Title"], textColor=emerald, fontSize=20, spaceAfter=4, alignment=0)
    h2 = ParagraphStyle(
        "EcoH2", parent=styles["Heading2"], textColor=emerald, fontSize=12.5, spaceBefore=12, spaceAfter=5
    )
    body = ParagraphStyle("EcoBody", parent=styles["BodyText"], textColor=text_dark, fontSize=9.2, leading=13)
    small = ParagraphStyle("EcoSmall", parent=styles["BodyText"], textColor=muted, fontSize=8.0, leading=11)
    notice_style = ParagraphStyle(
        "EcoNotice", parent=styles["BodyText"], textColor=colors.HexColor("#7C2D12"), fontSize=8.5, leading=12
    )

    methodology = build_methodology_summary(settings)
    period_label = f"{start_date or 'Beginning'} to {end_date or 'Present'}"
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    story: list[Any] = []

    # Header
    story.append(Paragraph("EcoGen Insight — Internal ESG-Oriented AI Impact Report", h1))
    story.append(Paragraph(f"Reporting Period: <b>{period_label}</b> &nbsp;|&nbsp; Generated: {generated_at}", small))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=1.5, color=teal))
    story.append(Spacer(1, 8))

    # Non-certification disclaimer box
    disclaimer_tbl = Table(
        [[Paragraph(f"<b>Important Notice:</b> {methodology['disclaimer']}", notice_style)]],
        colWidths=[17.4 * cm],
    )
    disclaimer_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7ED")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#FDBA74")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(disclaimer_tbl)

    # 1. Executive Summary
    story.append(Paragraph("1. Executive Summary", h2))
    total_req = summary.get("total_requests", 0)
    if total_req == 0:
        story.append(
            Paragraph(
                "No AI requests were recorded during the selected reporting period. All sustainability "
                "indicators are reported as unavailable / zero activity.",
                body,
            )
        )
    else:
        story.append(
            Paragraph(
                f"During this period, EcoGen Insight processed <b>{total_req:,}</b> AI request(s) "
                f"(<b>{summary.get('successful_requests', 0):,}</b> successful, "
                f"<b>{summary.get('failed_requests', 0):,}</b> failed). "
                f"Estimated operational energy totaled <b>{_fmt_num(summary.get('total_energy_kwh'), 6, ' kWh')}</b>, "
                f"corresponding to <b>{_fmt_num(summary.get('total_carbon_kg_co2e'), 6, ' kg CO₂e')}</b> "
                f"and <b>{_fmt_num(summary.get('total_water_liters'), 4, ' L')}</b> of estimated water use. "
                f"Versus the configured baseline model (<b>{settings.baseline_model_id}</b>), "
                f"routing saved an estimated <b>{_fmt_num(summary.get('carbon_saved_kg_co2e'), 6, ' kg CO₂e')}</b>"
                + (
                    f" ({summary['carbon_saved_pct']:.1f}% reduction)."
                    if summary.get("carbon_saved_pct") is not None
                    else "."
                ),
                body,
            )
        )

    # 2. Reporting Period and System Scope
    story.append(Paragraph("2. Reporting Period and System Scope", h2))
    scope_data = [
        ["Attribute", "Value"],
        ["Reporting Window", period_label],
        ["System Version", f"EcoGen Insight v{settings.app_version}"],
        ["Methodology Version", methodology["methodology_version"]],
        ["Baseline Comparator Model", settings.baseline_model_id],
        ["Prompt Storage Policy", settings.prompt_storage_mode],
        ["Demo Mode Enabled", "Yes (includes simulated records where labeled)" if settings.demo_mode else "No"],
    ]
    scope_tbl = Table(scope_data, colWidths=[6.2 * cm, 11.2 * cm])
    scope_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), emerald),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.4, border_clr),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_bg]),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(scope_tbl)

    # 3. AI Request Volume and Model Distribution
    story.append(Paragraph("3. AI Request Volume and Model Distribution", h2))
    if not models:
        story.append(Paragraph("No model activity recorded in this period.", body))
    else:
        m_rows = [["Model ID", "Provider", "Requests", "Success %", "In/Out Tokens", "Avg Latency (ms)"]]
        for m in models:
            tok_str = f"{m.get('input_tokens', 0):,} / {m.get('output_tokens', 0):,}"
            m_rows.append(
                [
                    str(m["model_id"]),
                    str(m["provider"]),
                    str(m["requests"]),
                    f"{m.get('success_rate_pct', 0.0):.1f}%",
                    tok_str,
                    _fmt_num(m.get("avg_latency_ms"), 1),
                ]
            )
        m_tbl = Table(m_rows, colWidths=[4.8 * cm, 2.2 * cm, 1.9 * cm, 2.1 * cm, 3.4 * cm, 3.0 * cm])
        m_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), emerald),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                    ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
                    ("GRID", (0, 0), (-1, -1), 0.4, border_clr),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_bg]),
                    ("PADDING", (0, 0), (-1, -1), 4.5),
                ]
            )
        )
        story.append(m_tbl)

    # 4. Energy, Carbon, and Water Indicators
    story.append(Paragraph("4. Energy, Carbon, and Water Indicators (Estimated)", h2))
    kpi_rows = [
        ["Indicator", "Recorded Total", "Baseline Comparison", "Estimated Savings", "Label"],
        [
            "Energy (kWh)",
            _fmt_num(summary.get("total_energy_kwh"), 6),
            _fmt_num(summary.get("baseline_energy_kwh"), 6),
            _fmt_num(summary.get("energy_saved_kwh"), 6),
            "Estimated",
        ],
        [
            "Carbon (kg CO₂e)",
            _fmt_num(summary.get("total_carbon_kg_co2e"), 6),
            _fmt_num(summary.get("baseline_carbon_kg_co2e"), 6),
            _fmt_num(summary.get("carbon_saved_kg_co2e"), 6),
            "Estimated",
        ],
        [
            "Water (Liters)",
            _fmt_num(summary.get("total_water_liters"), 4),
            _fmt_num(summary.get("baseline_water_liters"), 4),
            _fmt_num(summary.get("water_saved_liters"), 4),
            "Estimated" if settings.enable_water_estimates else "Unavailable",
        ],
        [
            "Estimated API Cost (USD)",
            _fmt_num(summary.get("total_estimated_cost_usd"), 5, ""),
            "—",
            "—",
            "Estimated",
        ],
    ]
    kpi_tbl = Table(kpi_rows, colWidths=[3.8 * cm, 3.3 * cm, 3.5 * cm, 3.4 * cm, 3.4 * cm])
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), teal),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                ("ALIGN", (1, 1), (3, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.4, border_clr),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_bg]),
                ("PADDING", (0, 0), (-1, -1), 4.5),
            ]
        )
    )
    story.append(kpi_tbl)

    # 5. Trends and Model-Level Comparisons
    story.append(Paragraph("5. Trends and Model-Level Comparisons", h2))
    trends = summary.get("trends", [])
    if not trends:
        story.append(Paragraph("No daily trend data available for this period.", body))
    else:
        t_rows = [["Date", "Requests", "Energy (kWh)", "Carbon (kg CO₂e)", "Water (L)", "Avg Latency (ms)"]]
        for t in trends[-14:]:
            t_rows.append(
                [
                    str(t["date"]),
                    str(t["requests"]),
                    _fmt_num(t.get("energy_kwh"), 6),
                    _fmt_num(t.get("carbon_kg_co2e"), 6),
                    _fmt_num(t.get("water_liters"), 4),
                    _fmt_num(t.get("avg_latency_ms"), 1),
                ]
            )
        t_tbl = Table(t_rows, colWidths=[2.8 * cm, 2.0 * cm, 3.2 * cm, 3.4 * cm, 2.8 * cm, 3.2 * cm])
        t_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), emerald),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.0),
                    ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                    ("GRID", (0, 0), (-1, -1), 0.4, border_clr),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_bg]),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t_tbl)

    # 6. Optimization Actions, Target Progress & Application Assessments
    story.append(Paragraph("6. Optimization Actions, CO₂ Target &amp; Estimated Savings", h2))
    if organisation:
        story.append(Paragraph(f"<b>Organisation Scope:</b> {organisation}", body))
    if target_info and target_info.get("configured"):
        story.append(
            Paragraph(
                f"<b>CO₂ Reduction Target:</b> {target_info['target_reduction_pct']:.1f}% vs. baseline model "
                f"| <b>Achieved (estimated):</b> "
                f"{_fmt_num(target_info.get('achieved_reduction_pct'), 1, '%')} "
                f"| <b>Progress:</b> {_fmt_num(target_info.get('progress_pct'), 1, '%')} "
                f"({target_info.get('status', 'in_progress')}).",
                body,
            )
        )
    for action in _build_optimization_actions(summary, models):
        story.append(Paragraph(f"• {action}", body))

    if assessments:
        story.append(Spacer(1, 5))
        story.append(Paragraph("<b>Saved AI Application Assessments &amp; Top Strategies (Estimated)</b>", body))
        as_rows = [["App Name", "Tier", "Req/Day", "Est. Yearly CO₂e (kg)", "Top Recommended Strategy"]]
        for a in assessments[:12]:
            strats = a.get("strategies") or []
            top = max(strats, key=lambda s: s.get("estimated_yearly_co2e_saved_kg") or 0.0) if strats else None
            top_txt = (
                f"{top['title']} (~{top['estimated_yearly_co2e_saved_kg']} kg/yr saved, est.)"
                if top
                else "—"
            )
            as_rows.append(
                [
                    str(a.get("app_name", "")),
                    str(a.get("model_size", "")),
                    str(a.get("requests_per_day", "")),
                    _fmt_num(a.get("yearly_co2e_kg"), 2),
                    top_txt,
                ]
            )
        as_tbl = Table(as_rows, colWidths=[3.4 * cm, 2.5 * cm, 1.8 * cm, 3.0 * cm, 6.7 * cm])
        as_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), teal),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.6),
                    ("GRID", (0, 0), (-1, -1), 0.35, border_clr),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate_bg]),
                    ("PADDING", (0, 0), (-1, -1), 3.8),
                ]
            )
        )
        story.append(as_tbl)

    # 7. Data Sources, Assumptions, Methodology & Limitations
    story.append(Paragraph("7. Data Sources, Assumptions, Calculation Methodology, and Limitations", h2))
    story.append(
        Paragraph(
            f"<b>Energy Formula:</b> {methodology['formulas']['energy_kwh']}<br/>"
            f"<b>Carbon Formula:</b> {methodology['formulas']['carbon_kg_co2e']}<br/>"
            f"<b>Water Formula:</b> {methodology['formulas']['water_liters']}<br/>"
            f"<b>Parameters:</b> PUE = {settings.datacenter_pue}, "
            f"Grid CI = {settings.grid_carbon_intensity_kg_per_kwh} kg CO₂e/kWh, "
            f"Water Factor = "
            f"{settings.water_liters_per_kwh if settings.enable_water_estimates else 'Disabled'} L/kWh.",
            body,
        )
    )
    story.append(Spacer(1, 3))
    for lim in methodology["limitations"]:
        story.append(Paragraph(f"• {lim}", small))

    # 8. Missing Data and Measurement-Quality Notes
    story.append(Paragraph("8. Missing Data and Measurement-Quality Notes", h2))
    dq_list = summary.get("data_quality_breakdown", [])
    if not dq_list:
        story.append(Paragraph("No data-quality records present for this period.", body))
    else:
        for item in dq_list:
            story.append(Paragraph(f"• <b>{item['data_quality']}</b>: {item['count']} record(s)", body))
    missing_energy = max(0, (summary.get("total_requests", 0) or 0) - (summary.get("energy_record_count", 0) or 0))
    if missing_energy > 0:
        story.append(
            Paragraph(
                f"Note: {missing_energy} record(s) did not have complete energy estimates (e.g., failed requests or "
                "unavailable token counts) and are excluded from sums rather than filled with fabricated values.",
                small,
            )
        )

    # 9. Appendix
    story.append(Paragraph("9. Appendix — Recent Audit References (Up to 20 Records)", h2))
    if not records:
        story.append(Paragraph("No request audit references available.", body))
    else:
        a_rows = [["Request ID (short)", "Date", "Task / Complexity", "Model", "Status", "Est. CO₂e (kg)"]]
        for r in records[:20]:
            a_rows.append(
                [
                    str(r["request_id"])[:12],
                    str(r["timestamp"])[:10],
                    f"{r['task_category']} / {r['complexity']}",
                    str(r["selected_model"]),
                    str(r["status"]),
                    _fmt_num(r.get("carbon_kg_co2e"), 6),
                ]
            )
        a_tbl = Table(a_rows, colWidths=[2.8 * cm, 2.2 * cm, 3.6 * cm, 3.7 * cm, 2.0 * cm, 3.1 * cm])
        a_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.4),
                    ("ALIGN", (5, 1), (5, -1), "RIGHT"),
                    ("GRID", (0, 0), (-1, -1), 0.35, border_clr),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("PADDING", (0, 0), (-1, -1), 3.5),
                ]
            )
        )
        story.append(a_tbl)

    doc.build(story)
    return buffer.getvalue()
