from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from control_center import __version__
from control_center.api.deps import SessionDep
from control_center.config import get_settings
from control_center.schemas import HealthRead
from control_center.services.storage import check_artifact_storage

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthRead)
async def health() -> HealthRead:
    settings = get_settings()
    return HealthRead(status="ok", version=__version__, environment=settings.app_env)


@router.get("/ready")
async def ready(session: SessionDep) -> dict[str, object]:
    await session.execute(text("SELECT 1"))
    storage_ok = await check_artifact_storage()
    return {
        "status": "ok" if storage_ok else "degraded",
        "database": True,
        "artifact_storage": storage_ok,
    }
