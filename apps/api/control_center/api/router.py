from __future__ import annotations

from fastapi import APIRouter

from control_center.api.routes import (
    agents,
    auth,
    experiments,
    health,
    integrations,
    issues,
    model_profiles,
    projects,
    pull_requests,
    users,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(model_profiles.router)
api_router.include_router(integrations.router)
api_router.include_router(experiments.router)
api_router.include_router(projects.router)
api_router.include_router(issues.router)
api_router.include_router(pull_requests.router)
api_router.include_router(agents.router)
