from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from control_center import __version__
from control_center.api.router import api_router
from control_center.config import get_settings
from control_center.db import SessionLocal
from control_center.rate_limit import RateLimitMiddleware
from control_center.services.storage import ensure_artifact_bucket
from control_center.services.tenancy import ensure_seed_data

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with SessionLocal() as session:
        await ensure_seed_data(session)
    try:
        await ensure_artifact_bucket()
    except Exception as exc:
        # Readiness reports storage health; project APIs remain available so
        # the private server can still be inspected during infrastructure issues.
        logger.warning("Artifact bucket is not ready: %s", exc)
    yield


settings = get_settings()
app = FastAPI(
    title="Project Control Center",
    version=__version__,
    lifespan=lifespan,
    # FastAPI 0.165's native log exporter currently conflicts with the
    # installed OpenTelemetry API. Tracing can be enabled after alignment.
    telemetry={"logs": False},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="cc_oidc_transaction",
    max_age=600,
    same_site="lax",
    https_only=settings.session_cookie_secure,
)
app.include_router(api_router)


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"name": "Project Control Center", "docs": "/docs", "api": "/api/v1"}
