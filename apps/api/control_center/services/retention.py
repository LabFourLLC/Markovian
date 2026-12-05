from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.config import get_settings
from control_center.db import SessionLocal
from control_center.models import (
    AuthSession,
    PullRequestFeedback,
    RunEvent,
    WebhookDelivery,
)


async def prune_retention(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    settings = get_settings()
    if not settings.retention_enabled:
        return {}
    current = now or datetime.now(UTC)
    removed: dict[str, int] = {}

    if settings.retention_webhook_days > 0:
        cutoff = current - timedelta(days=settings.retention_webhook_days)
        result = await session.execute(
            delete(WebhookDelivery).where(WebhookDelivery.received_at < cutoff)
        )
        removed["webhook_deliveries"] = int(result.rowcount or 0)
    if settings.retention_run_event_days > 0:
        cutoff = current - timedelta(days=settings.retention_run_event_days)
        result = await session.execute(delete(RunEvent).where(RunEvent.created_at < cutoff))
        removed["run_events"] = int(result.rowcount or 0)
    if settings.retention_feedback_days > 0:
        cutoff = current - timedelta(days=settings.retention_feedback_days)
        result = await session.execute(
            delete(PullRequestFeedback).where(PullRequestFeedback.created_at < cutoff)
        )
        removed["pull_request_feedback"] = int(result.rowcount or 0)

    result = await session.execute(delete(AuthSession).where(AuthSession.expires_at < current))
    removed["expired_sessions"] = int(result.rowcount or 0)
    await session.flush()
    return removed


async def main() -> None:
    async with SessionLocal() as session:
        removed = await prune_retention(session)
        await session.commit()
        print(removed)


if __name__ == "__main__":
    asyncio.run(main())
