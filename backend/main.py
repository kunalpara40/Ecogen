"""EcoGen Insight FastAPI application entrypoint."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.agent.router import ModelRouter
from backend.api.analytics import router as analytics_router
from backend.api.assessments import router as assessments_router
from backend.api.auth import router as auth_router
from backend.api.carbon_intensity import router as carbon_intensity_router
from backend.api.chat import router as chat_router
from backend.api.imports import router as imports_router
from backend.api.reports import router as reports_router
from backend.config import PROJECT_ROOT, Settings, get_settings
from backend.database.connection import Database
from backend.database.repository import RequestRepository
from backend.models.manager import ModelManager
from backend.sustainability.carbon_intensity import CarbonIntensityService

FRONTEND_DIR = PROJECT_ROOT / "frontend"


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or get_settings()

    app = FastAPI(
        title=active_settings.app_name,
        version=active_settings.app_version,
        description=(
            "AI-powered sustainability platform for quality-constrained model routing, "
            "transparent environmental-impact tracking, and ESG-oriented reporting."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(active_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Wire dependencies on app.state
    db = Database(active_settings.resolve_db_path())
    repo = RequestRepository(db)
    model_manager = ModelManager(active_settings)
    model_router = ModelRouter(model_manager, active_settings)
    carbon_intensity_service = CarbonIntensityService(active_settings, db)

    app.state.settings = active_settings
    app.state.db = db
    app.state.repo = repo
    app.state.model_manager = model_manager
    app.state.router = model_router
    app.state.carbon_intensity_service = carbon_intensity_service

    app.include_router(auth_router)
    app.include_router(assessments_router)
    app.include_router(imports_router)
    app.include_router(chat_router)
    app.include_router(analytics_router)
    app.include_router(reports_router)
    app.include_router(carbon_intensity_router)

    @app.get("/api/health", tags=["health"])
    async def health_check() -> dict[str, Any]:
        available = model_manager.get_available_profiles(prefer_live_only=False)
        live = [p.model_id for p in available if not p.is_simulated]
        return {
            "status": "ok",
            "app": active_settings.app_name,
            "version": active_settings.app_version,
            "demo_mode": active_settings.demo_mode,
            "live_models_configured": len(live),
            "total_available_models": len(available),
            "providers": {
                "ollama_enabled": active_settings.ollama_enabled,
                "grok_configured": bool(active_settings.grok_api_key),
                "gemini_configured": bool(active_settings.gemini_api_key),
                "demo_simulation_enabled": active_settings.demo_mode,
            },
            "database_ready": True,
        }

    # Serve plain HTML/CSS/JS frontend from the same origin
    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        async def serve_landing() -> FileResponse:
            landing_path = FRONTEND_DIR / "landing.html"
            if landing_path.is_file():
                return FileResponse(str(landing_path))
            return FileResponse(str(FRONTEND_DIR / "index.html"))

        @app.get("/dashboard", include_in_schema=False)
        @app.get("/app", include_in_schema=False)
        async def serve_dashboard() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "index.html"))

        @app.get("/login", include_in_schema=False)
        async def serve_login() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "login.html"))

        @app.get("/signup", include_in_schema=False)
        async def serve_signup() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "signup.html"))

        @app.get("/{asset_name}", include_in_schema=False)
        async def serve_root_asset(asset_name: str):
            target = (FRONTEND_DIR / asset_name).resolve()
            if (
                target.parent == FRONTEND_DIR.resolve()
                and target.is_file()
                and Path(asset_name).suffix in {".css", ".js", ".svg", ".png", ".ico", ".html"}
            ):
                return FileResponse(str(target))
            return FileResponse(str(FRONTEND_DIR / "landing.html"))

    return app


app = create_app()
