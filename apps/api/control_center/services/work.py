from __future__ import annotations

import uuid
from collections.abc import Sequence

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.models import (
    ActivityEvent,
    Deliverable,
    Issue,
    Milestone,
    Project,
    WorkflowState,
)


async def get_project(
    session: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID
) -> Project:
    project = await session.scalar(
        select(Project).where(Project.id == project_id,
                              Project.workspace_id == workspace_id)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


async def get_issue(session: AsyncSession, workspace_id: uuid.UUID, issue_id: uuid.UUID) -> Issue:
    issue = await session.scalar(
        select(Issue)
        .join(Project, Project.id == Issue.project_id)
        .where(Issue.id == issue_id, Project.workspace_id == workspace_id)
    )
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    return issue


async def get_default_state(session: AsyncSession, workspace_id: uuid.UUID) -> WorkflowState:
    state = await session.scalar(
        select(WorkflowState)
        .where(WorkflowState.workspace_id == workspace_id)
        .order_by(WorkflowState.position)
        .limit(1)
    )
    if state is None:
        raise HTTPException(
            status_code=409, detail="Workspace has no workflow states")
    return state


async def validate_state(
    session: AsyncSession, workspace_id: uuid.UUID, state_id: uuid.UUID
) -> None:
    state = await session.scalar(
        select(WorkflowState).where(
            WorkflowState.id == state_id,
            WorkflowState.workspace_id == workspace_id,
        )
    )
    if state is None:
        raise HTTPException(
            status_code=422, detail="Workflow state does not belong to workspace")


async def validate_issue_links(
    session: AsyncSession,
    project_id: uuid.UUID,
    milestone_id: uuid.UUID | None,
    deliverable_id: uuid.UUID | None,
) -> None:
    if milestone_id is not None:
        milestone = await session.scalar(
            select(Milestone).where(
                Milestone.id == milestone_id,
                Milestone.project_id == project_id,
            )
        )
        if milestone is None:
            raise HTTPException(
                status_code=422, detail="Milestone does not belong to project")
    if deliverable_id is not None:
        deliverable = await session.scalar(
            select(Deliverable).where(
                Deliverable.id == deliverable_id,
                Deliverable.project_id == project_id,
            )
        )
        if deliverable is None:
            raise HTTPException(
                status_code=422, detail="Deliverable does not belong to project")


async def next_issue_number(session: AsyncSession, project_id: uuid.UUID) -> int:
    current = await session.scalar(
        select(func.max(Issue.number)).where(Issue.project_id == project_id)
    )
    return int(current or 0) + 1


async def create_issue(
    session: AsyncSession,
    *,
    project: Project,
    title: str,
    description: str = "",
    state_id: uuid.UUID | None = None,
    milestone_id: uuid.UUID | None = None,
    deliverable_id: uuid.UUID | None = None,
    priority: str = "none",
    estimate: int | None = None,
) -> Issue:
    if state_id is None:
        state_id = (await get_default_state(session, project.workspace_id)).id
    else:
        await validate_state(session, project.workspace_id, state_id)
    await validate_issue_links(session, project.id, milestone_id, deliverable_id)

    max_rank = await session.scalar(
        select(func.max(Issue.rank)).where(
            Issue.project_id == project.id,
            Issue.state_id == state_id,
        )
    )
    issue = Issue(
        project_id=project.id,
        number=await next_issue_number(session, project.id),
        title=title,
        description=description,
        state_id=state_id,
        milestone_id=milestone_id,
        deliverable_id=deliverable_id,
        priority=priority,
        estimate=estimate,
        rank=float(max_rank or 0.0) + 1000.0,
    )
    session.add(issue)
    await session.flush()
    session.add(
        ActivityEvent(
            workspace_id=project.workspace_id,
            project_id=project.id,
            issue_id=issue.id,
            actor_type="user",
            event_type="issue.created",
            payload={"title": issue.title, "number": issue.number},
        )
    )
    return issue


async def list_project_issues(session: AsyncSession, project_id: uuid.UUID) -> Sequence[Issue]:
    result = await session.scalars(
        select(Issue).where(Issue.project_id == project_id).order_by(
            Issue.rank, Issue.number)
    )
    return result.all()
