"""ESG report download endpoint (GET /api/reports/esg)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from backend.reporting.esg_report import generate_esg_csv, generate_esg_pdf

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/esg")
async def download_esg_report(
    request: Request,
    start_date: str | None = Query(default=None, description="Inclusive start date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Inclusive end date (YYYY-MM-DD)"),
    format: str = Query(default="pdf", description="Report format: pdf or csv"),
) -> Response:
    fmt = format.strip().lower()
    if fmt not in {"pdf", "csv"}:
        raise HTTPException(status_code=400, detail="Format must be 'pdf' or 'csv'.")

    state = request.app.state
    summary = state.repo.get_summary(start_date=start_date, end_date=end_date)
    models = state.repo.get_model_breakdown(start_date=start_date, end_date=end_date)
    records = state.repo.list_requests(start_date=start_date, end_date=end_date, limit=1000)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    period_slug = f"{start_date or 'all'}_{end_date or stamp}"

    if fmt == "csv":
        data = generate_esg_csv(records)
        filename = f"ecogen_insight_esg_{period_slug}.csv"
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    pdf_bytes = generate_esg_pdf(
        summary=summary,
        models=models,
        records=records,
        start_date=start_date,
        end_date=end_date,
        settings=state.settings,
    )
    filename = f"ecogen_insight_esg_{period_slug}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
