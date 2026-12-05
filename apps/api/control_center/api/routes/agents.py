from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from control_center.api.deps import ContextDep, SessionDep
from control_center.models import (
    AgentDefinition,
    AgentRun,
    Artifact,
    Proposal,
    RunEvent,
    ToolInvocation,
)
from control_center.schemas import (
    AgentDefinitionRead,
    AgentRunCreate,
    AgentRunRead,
    ProposalDecision,
    ProposalRead,
    RunEventRead,
    ToolInvocationRead,
)
from control_center.services.proposals import decide_proposal, get_proposal
from control_center.services.work import get_issue, get_project

router = APIRouter(tags=["agents"])
TERMINAL_STATUSES = {"succeeded", "failed", "cancelled", "timed_out"}


@router.get("/agents", response_model=list[AgentDefinitionRead])
async def list_agents(session: SessionDep, context: ContextDep) -> list[AgentDefinition]:
    result = await session.scalars(
        select(AgentDefinition)
        .where(AgentDefinition.workspace_id == context.workspace_id)
        .order_by(AgentDefinition.slug, AgentDefinition.revision.desc())
    )
    return list(result.all())


@router.get("/agents/{slug}", response_model=AgentDefinitionRead)
async def read_agent(
    slug: str,
    session: SessionDep,
    context: ContextDep,
) -> AgentDefinition:
    definition = await session.scalar(
        select(AgentDefinition)
        .where(
            AgentDefinition.workspace_id == context.workspace_id,
            AgentDefinition.slug == slug,
        )
        .order_by(AgentDefinition.revision.desc())
        .limit(1)
    )
    if definition is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return definition


@router.post("/agent-runs", response_model=AgentRunRead, status_code=status.HTTP_201_CREATED)
async def create_agent_run(
    payload: AgentRunCreate,
    session: SessionDep,
    context: ContextDep,
) -> AgentRun:
    definition = await session.scalar(
        select(AgentDefinition)
        .where(
            AgentDefinition.workspace_id == context.workspace_id,
            AgentDefinition.slug == payload.agent_slug,
        )
        .order_by(AgentDefinition.revision.desc())
        .limit(1)
    )
    if definition is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if not definition.is_active:
        raise HTTPException(status_code=409, detail="Agent is not enabled for this workspace")

    project_id = payload.project_id
    issue = None
    if payload.issue_id is not None:
        issue = await get_issue(session, context.workspace_id, payload.issue_id)
        if project_id is not None and project_id != issue.project_id:
            raise HTTPException(status_code=422, detail="Issue does not belong to project")
        project_id = issue.project_id
    if project_id is not None:
        await get_project(session, context.workspace_id, project_id)
    if definition.slug == "project-planner" and project_id is None:
        raise HTTPException(status_code=422, detail="Project Planner requires a project")

    source_artifact_id = None
    tool_scope: dict = {}
    if payload.mode == "execute":
        if issue is None or payload.plan_artifact_id is None:
            raise HTTPException(
                status_code=422,
                detail="Execution requires an approved implementation plan",
            )
        artifact = await session.scalar(
            select(Artifact).where(
                Artifact.id == payload.plan_artifact_id,
                Artifact.workspace_id == context.workspace_id,
                Artifact.issue_id == issue.id,
            )
        )
        if artifact is None or artifact.kind != "implementation_plan":
            raise HTTPException(status_code=404, detail="Implementation plan not found")
        if artifact.approval_status != "approved":
            raise HTTPException(
                status_code=409,
                detail="Implementation plan must be approved before execution",
            )
        source_artifact_id = artifact.id
        branch = f"agent/{issue.number}-{uuid.uuid4().hex[:8]}"
        tool_scope = {
            "plan_artifact_id": str(artifact.id),
            "branch": branch,
            "approved_tools": [],
        }

    run = AgentRun(
        workspace_id=context.workspace_id,
        project_id=project_id,
        issue_id=payload.issue_id,
        agent_definition_id=definition.id,
        mode=payload.mode,
        prompt=payload.prompt,
        status="queued",
        source_artifact_id=source_artifact_id,
        tool_scope=tool_scope,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return run


@router.get("/agent-runs", response_model=list[AgentRunRead])
async def list_agent_runs(
    session: SessionDep,
    context: ContextDep,
    project_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[AgentRun]:
    query = (
        select(AgentRun)
        .where(AgentRun.workspace_id == context.workspace_id)
        .order_by(AgentRun.created_at.desc())
        .limit(min(max(limit, 1), 100))
    )
    if project_id is not None:
        query = query.where(AgentRun.project_id == project_id)
    result = await session.scalars(query)
    return list(result.all())


@router.get("/agent-runs/{run_id}", response_model=AgentRunRead)
async def read_agent_run(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> AgentRun:
    run = await session.scalar(
        select(AgentRun).where(
            AgentRun.id == run_id,
            AgentRun.workspace_id == context.workspace_id,
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.post("/agent-runs/{run_id}/cancel", response_model=AgentRunRead)
async def cancel_agent_run(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> AgentRun:
    run = await read_agent_run(run_id, session, context)
    if run.status in TERMINAL_STATUSES:
        return run
    run.status = "cancelled"
    run.completed_at = datetime.now(UTC)
    run.capability_token_hash = None
    run.capability_expires_at = None
    await session.commit()
    await session.refresh(run)
    return run


@router.get("/agent-runs/{run_id}/events", response_model=list[RunEventRead])
async def list_run_events(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
    after: int = 0,
) -> list[RunEvent]:
    await read_agent_run(run_id, session, context)
    result = await session.scalars(
        select(RunEvent)
        .where(RunEvent.run_id == run_id, RunEvent.sequence > after)
        .order_by(RunEvent.sequence)
        .limit(1000)
    )
    return list(result.all())


@router.get(
    "/agent-runs/{run_id}/tool-invocations",
    response_model=list[ToolInvocationRead],
)
async def list_tool_invocations(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[ToolInvocation]:
    await read_agent_run(run_id, session, context)
    result = await session.scalars(
        select(ToolInvocation)
        .where(ToolInvocation.run_id == run_id)
        .order_by(ToolInvocation.started_at)
    )
    return list(result.all())


@router.get("/agent-runs/{run_id}/events/stream")
async def stream_run_events(
    run_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    context: ContextDep,
) -> StreamingResponse:
    await read_agent_run(run_id, session, context)
    last_event_id = request.headers.get("last-event-id", "0")
    try:
        last_sequence = int(last_event_id)
    except ValueError:
        last_sequence = 0

    async def events() -> AsyncIterator[str]:
        nonlocal last_sequence
        yield "retry: 1000\n\n"
        while True:
            if await request.is_disconnected():
                break
            result = await session.scalars(
                select(RunEvent)
                .where(
                    RunEvent.run_id == run_id,
                    RunEvent.sequence > last_sequence,
                )
                .order_by(RunEvent.sequence)
                .limit(200)
            )
            batch = list(result.all())
            for event in batch:
                last_sequence = event.sequence
                data = {
                    "id": str(event.id),
                    "run_id": str(event.run_id),
                    "sequence": event.sequence,
                    "type": event.type,
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat(),
                }
                yield (
                    f"id: {event.sequence}\n"
                    f"event: message\n"
                    f"data: {json.dumps(data, default=str)}\n\n"
                )

            run = await session.get(AgentRun, run_id)
            if run is not None:
                await session.refresh(run)
            if run is not None and run.status in TERMINAL_STATUSES and not batch:
                yield f'event: end\ndata: {{"status": "{run.status}"}}\n\n'
                break
            if not batch:
                yield ": heartbeat\n\n"
                await asyncio.sleep(0.5)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/proposals", response_model=list[ProposalRead])
async def list_proposals(
    session: SessionDep,
    context: ContextDep,
    project_id: uuid.UUID | None = None,
    status: str = "pending",
) -> list[Proposal]:
    query = (
        select(Proposal)
        .where(Proposal.workspace_id == context.workspace_id)
        .order_by(Proposal.created_at.desc())
    )
    if project_id is not None:
        query = query.where(Proposal.project_id == project_id)
    if status != "all":
        query = query.where(Proposal.status == status)
    result = await session.scalars(query)
    return list(result.all())


@router.get("/proposals/{proposal_id}", response_model=ProposalRead)
async def read_proposal(
    proposal_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> Proposal:
    return await get_proposal(session, context.workspace_id, proposal_id)


@router.post("/proposals/{proposal_id}/decision", response_model=ProposalRead)
async def decide_on_proposal(
    proposal_id: uuid.UUID,
    payload: ProposalDecision,
    session: SessionDep,
    context: ContextDep,
) -> Proposal:
    return await decide_proposal(
        session,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        proposal_id=proposal_id,
        decision=payload.decision,
        reason=payload.reason,
    )
