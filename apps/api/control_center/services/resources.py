from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.models import ExternalResource, IntegrationConnection, ProjectResourceLink


async def get_linked_repository(
    session: AsyncSession,
    project_id: uuid.UUID,
) -> tuple[ExternalResource, IntegrationConnection] | None:
    row = await session.execute(
        select(ExternalResource, IntegrationConnection)
        .join(
            ProjectResourceLink,
            ProjectResourceLink.resource_id == ExternalResource.id,
        )
        .join(
            IntegrationConnection,
            IntegrationConnection.id == ExternalResource.connection_id,
        )
        .where(
            ProjectResourceLink.project_id == project_id,
            ExternalResource.resource_type == "repository",
            IntegrationConnection.status == "active",
        )
        .order_by(ProjectResourceLink.created_at)
        .limit(1)
    )
    result = row.first()
    return (result[0], result[1]) if result is not None else None
