"""Optional PostgreSQL integration coverage.

Set TEST_DATABASE_URL to a disposable database, for example:

    TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:55432/postgres

The fixture creates and drops the application tables, so never point it at a
persistent or shared database.
"""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from control_center.agents.runtime import FakeAgentRuntime
from control_center.models import AgentDefinition, AgentRun, Base, Project, Workspace
from control_center.services.tenancy import ensure_seed_data
from control_center.worker import RunWorker

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database",
)


@pytest_asyncio.fixture
async def postgres_session_factory():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(
        engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        await ensure_seed_data(session)
    yield factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_skip_locked_claims_are_distinct(postgres_session_factory) -> None:
    async with postgres_session_factory() as session:
        workspace = await session.scalar(select(Workspace).limit(1))
        definition = await session.scalar(
            select(AgentDefinition)
            .where(AgentDefinition.slug == "project-planner")
            .order_by(AgentDefinition.revision.desc())
            .limit(1)
        )
        project = Project(
            workspace_id=workspace.id,
            key="PGLOCK",
            name="PostgreSQL locking",
            description="",
        )
        session.add(project)
        await session.flush()
        run_ids = []
        for index in range(2):
            run = AgentRun(
                workspace_id=workspace.id,
                project_id=project.id,
                agent_definition_id=definition.id,
                agent_slug=definition.slug,
                mode="plan",
                status="queued",
                prompt=f"Concurrent run {index}",
            )
            session.add(run)
            await session.flush()
            run_ids.append(run.id)
        await session.commit()

    first = RunWorker(runtime=FakeAgentRuntime(),
                      session_factory=postgres_session_factory)
    second = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=postgres_session_factory)
    claimed = await asyncio.gather(first.claim_next_run(), second.claim_next_run())
    assert all(run_id is not None for run_id in claimed)
    assert set(claimed) == set(run_ids)
    assert len(set(claimed)) == 2

    async with postgres_session_factory() as session:
        statuses = {
            run.id: run.status
            for run in (
                await session.scalars(select(AgentRun).where(AgentRun.id.in_(run_ids)))
            ).all()
        }
        assert statuses == {run_id: "preparing" for run_id in run_ids}
        assert all(isinstance(run_id, uuid.UUID) for run_id in claimed)
