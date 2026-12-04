from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    assignments,
    audit_logs,
    dashboard,
    evaluation,
    incidents,
    ingestion,
    intelligence,
    resources,
)
from app.auth import routes as auth
from app.database.connection import create_database_engine, create_session_factory
from app.database.models import Base
from app.database.schema_updates import upgrade_database_schema
from app.ingestion.config import IngestionSettings
from app.ingestion.service import IngestionService

PROJECT_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
DEFAULT_FRONTEND_ORIGINS = [
    "https://disaster-relief-frontend-pearl.vercel.app",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]


def create_app(
    database_url: str | None = None, *, enable_ingestion: bool | None = None
) -> FastAPI:
    load_dotenv(dotenv_path=PROJECT_ENV_FILE)
    configured_origins = os.getenv("FRONTEND_ORIGINS")
    allowed_origins = (
        DEFAULT_FRONTEND_ORIGINS
        if configured_origins is None
        else [
            origin
            for value in configured_origins.split(",")
            if (origin := value.strip()) and "*" not in origin
        ]
    )
    engine = create_database_engine(database_url)
    session_factory = create_session_factory(engine)
    ingestion_settings = IngestionSettings.from_environment()
    if enable_ingestion is not None:
        ingestion_settings = IngestionSettings(
            enabled=enable_ingestion,
            timeout_seconds=ingestion_settings.timeout_seconds,
            firms_map_key=ingestion_settings.firms_map_key,
            firms_product=ingestion_settings.firms_product,
            intervals=ingestion_settings.intervals,
            resource_radius_km=ingestion_settings.resource_radius_km,
            eonet_recency_days=ingestion_settings.eonet_recency_days,
        )
    ingestion_service = IngestionService(session_factory, ingestion_settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        from app.auth.security import validate_jwt_configuration
        from app.duplicate_detection import DuplicateDetectionSettings

        validate_jwt_configuration()
        DuplicateDetectionSettings.from_environment()
        Base.metadata.create_all(bind=engine)
        upgrade_database_schema(engine)
        await ingestion_service.start()
        try:
            yield
        finally:
            try:
                await ingestion_service.stop()
            finally:
                engine.dispose()

    application = FastAPI(
        title="Disaster Relief Engine",
        description=(
            "A simulated decision-support backend for incident prioritization and resource "
            "visibility. It does not dispatch real emergency resources."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.ingestion_service = ingestion_service
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(incidents.router)
    application.include_router(resources.router)
    application.include_router(audit_logs.router)
    application.include_router(dashboard.router)
    application.include_router(intelligence.router)
    application.include_router(ingestion.router)
    application.include_router(assignments.router)
    application.include_router(evaluation.router)
    application.include_router(auth.router)

    @application.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()

@app.get("/")
def home():
    return {"message": "Disaster Management Backend is running"}