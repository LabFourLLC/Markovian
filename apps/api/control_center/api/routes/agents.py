from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, or_, select

from control_center.api.deps import ContextDep, SessionDep
from control_center.config import get_settings
from control_center.models import (
    AgentDefinition,
    AgentRun,
    Artifact,
    ExternalPullRequest,
    Proposal,
    PullRequestFeedback,
    RunEvent,
    RunUsageEvent,
    ToolInvocation,
)
from control_center.schemas import (
    AgentDefinitionRead,
    AgentRunCreate,
    AgentRunPage,
    AgentRunRead,
    AgentRunTrace,
    ArtifactRead,
    InboxItem,
    ProposalDecision,
    ProposalRead,
    RunEventRead,
    RunUsageEventRead,
    ToolInvocationRead,
)
from control_center.services.executor_client import get_executor_client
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
    if payload.mode == "revise":
        raise HTTPException(
            status_code=422,
            detail="Use the pull-request continuation endpoint for revision runs",
        )

    source_artifact_id = None
    plan_snapshot = ""
    plan_content_hash = ""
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
        plan_snapshot = artifact.content
        plan_content_hash = hashlib.sha256(artifact.content.encode("utf-8")).hexdigest()
        branch = f"agent/{issue.number}-{uuid.uuid4().hex[:8]}"
        tool_scope = {
            "plan_artifact_id": str(artifact.id),
            "branch": branch,
            "approved_tools": [],
        }

    settings = get_settings()
    budget = (
        payload.budget.model_dump()
        if payload.budget is not None
        else {
            "max_total_tokens": settings.agent_run_max_total_tokens,
            "max_cost_usd": settings.agent_run_max_cost_usd,
        }
    )
    run = AgentRun(
        workspace_id=context.workspace_id,
        project_id=project_id,
        issue_id=payload.issue_id,
        agent_definition_id=definition.id,
        agent_slug=definition.slug,
        mode=payload.mode,
        prompt=payload.prompt,
        status="queued",
        source_artifact_id=source_artifact_id,
        plan_snapshot=plan_snapshot,
        plan_content_hash=plan_content_hash,
        tool_scope=tool_scope,
        budget=budget,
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
    issue_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    mode: str | None = None,
    agent_slug: str | None = None,
    limit: int = 50,
) -> list[AgentRun]:
    query = select(AgentRun).where(AgentRun.workspace_id == context.workspace_id)
    if project_id is not None:
        query = query.where(AgentRun.project_id == project_id)
    if issue_id is not None:
        query = query.where(AgentRun.issue_id == issue_id)
    if status_filter is not None:
        query = query.where(AgentRun.status == status_filter)
    if mode is not None:
        query = query.where(AgentRun.mode == mode)
    if agent_slug is not None:
        query = query.where(AgentRun.agent_slug == agent_slug)
    result = await session.scalars(
        query.order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(
            min(max(limit, 1), 100)
        )
    )
    return list(result.all())


def _encode_run_cursor(run: AgentRun) -> str:
    raw = f"{run.created_at.isoformat()}|{run.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_run_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        timestamp, run_id = raw.rsplit("|", 1)
        return datetime.fromisoformat(timestamp), uuid.UUID(run_id)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=422, detail="Invalid run cursor") from exc


@router.get("/agent-runs/page", response_model=AgentRunPage)
async def page_agent_runs(
    session: SessionDep,
    context: ContextDep,
    project_id: uuid.UUID | None = None,
    issue_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    mode: str | None = None,
    agent_slug: str | None = None,
    cursor: str | None = None,
    limit: int = 30,
) -> AgentRunPage:
    page_size = min(max(limit, 1), 100)
    query = select(AgentRun).where(AgentRun.workspace_id == context.workspace_id)
    if project_id is not None:
        query = query.where(AgentRun.project_id == project_id)
    if issue_id is not None:
        query = query.where(AgentRun.issue_id == issue_id)
    if status_filter is not None:
        query = query.where(AgentRun.status == status_filter)
    if mode is not None:
        query = query.where(AgentRun.mode == mode)
    if agent_slug is not None:
        query = query.where(AgentRun.agent_slug == agent_slug)
    if cursor is not None:
        created_at, run_id = _decode_run_cursor(cursor)
        query = query.where(
            or_(
                AgentRun.created_at < created_at,
                and_(AgentRun.created_at == created_at, AgentRun.id < run_id),
            )
        )
    result = await session.scalars(
        query.order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(page_size + 1)
    )
    rows = list(result.all())
    has_more = len(rows) > page_size
    items = rows[:page_size]
    return AgentRunPage(
        items=[AgentRunRead.model_validate(item) for item in items],
        next_cursor=_encode_run_cursor(items[-1]) if has_more and items else None,
    )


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


@router.get("/agent-runs/{run_id}/trace", response_model=AgentRunTrace)
async def read_agent_run_trace(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> AgentRunTrace:
    run = await read_agent_run(run_id, session, context)
    final_thinking = await session.scalar(
        select(RunEvent.payload)
        .where(
            RunEvent.run_id == run.id,
            RunEvent.type == "runtime.thinking",
        )
        .order_by(RunEvent.sequence.desc())
        .limit(1)
    )
    if isinstance(final_thinking, dict) and final_thinking.get("content"):
        thinking = str(final_thinking["content"])
    else:
        payloads = await session.scalars(
            select(RunEvent.payload)
            .where(
                RunEvent.run_id == run.id,
                RunEvent.type == "runtime.thinking_delta",
            )
            .order_by(RunEvent.sequence)
        )
        thinking = "".join(str((payload or {}).get("delta", "")) for payload in payloads)
    return AgentRunTrace(
        run_id=run.id,
        messages=list(run.messages or []),
        thinking=thinking,
    )


@router.post("/agent-runs/{run_id}/cancel", response_model=AgentRunRead)
async def cancel_agent_run(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> AgentRun:
    run = await read_agent_run(run_id, session, context)
    if run.status in TERMINAL_STATUSES:
        return run
    now = datetime.now(UTC)
    run.status = "cancelled"
    run.cancel_requested_at = now
    run.completed_at = now
    run.capability_token_hash = None
    run.capability_expires_at = None
    if run.approval_artifact_id is not None:
        approval = await session.get(Artifact, run.approval_artifact_id)
        if approval is not None and approval.approval_status == "draft":
            approval.approval_status = "rejected"
            approval.approved_by = context.user_id
            approval.approved_at = now
    last_sequence = await session.scalar(
        select(RunEvent.sequence)
        .where(RunEvent.run_id == run.id)
        .order_by(RunEvent.sequence.desc())
        .limit(1)
    )
    session.add(
        RunEvent(
            run_id=run.id,
            sequence=int(last_sequence or 0) + 1,
            type="run.cancelled",
            payload={"status": "cancelled", "actor_user_id": str(context.user_id)},
        )
    )
    await session.commit()

    executor = get_executor_client()
    if executor is not None and run.mode in {"execute", "revise"}:
        try:
            await executor.stop_run(run.id)
        except Exception:
            # The durable cancellation remains authoritative; the worker and
            # executor reaper will clean up a container if this call fails.
            pass
    await session.refresh(run)
    return run


@router.post(
    "/agent-runs/{run_id}/retry",
    response_model=AgentRunRead,
    status_code=status.HTTP_201_CREATED,
)
async def retry_agent_run(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> AgentRun:
    original = await read_agent_run(run_id, session, context)
    if original.status not in TERMINAL_STATUSES:
        raise HTTPException(status_code=409, detail="Only terminal runs can be retried")
    definition = await session.get(AgentDefinition, original.agent_definition_id)
    if definition is None or not definition.is_active:
        raise HTTPException(status_code=409, detail="The original agent is not available")

    external_execution = original.mode in {"execute", "revise"}
    approval_artifact = None
    status_value = "queued"
    pull_request = None
    tool_scope = {
        key: value
        for key, value in dict(original.tool_scope or {}).items()
        if key not in {"agent_slug", "agent_revision", "allowed_tools", "approval_policy"}
    }
    if external_execution:
        if original.source_artifact_id is None:
            raise HTTPException(status_code=409, detail="Execution plan is missing")
        plan = await session.get(Artifact, original.source_artifact_id)
        if plan is None or plan.approval_status != "approved":
            raise HTTPException(status_code=409, detail="Execution plan is no longer approved")
        if original.pull_request_id is not None:
            pull_request = await session.get(ExternalPullRequest, original.pull_request_id)
            if pull_request is None or pull_request.state != "open" or pull_request.merged:
                raise HTTPException(status_code=409, detail="The pull request is not open")
            tool_scope["branch"] = pull_request.head_branch
        else:
            issue_number = ""
            if original.issue_id is not None:
                issue = await get_issue(session, context.workspace_id, original.issue_id)
                issue_number = str(issue.number)
            tool_scope["branch"] = (
                f"agent/{issue_number}-{uuid.uuid4().hex[:8]}" if issue_number else ""
            )
        status_value = "awaiting_approval"
        approval_artifact = Artifact(
            workspace_id=context.workspace_id,
            issue_id=original.issue_id,
            kind="continuation_plan",
            name=f"Retry approval: {original.mode} run",
            content=(
                f"# Retry {original.mode} run\n\n"
                f"Original run: `{original.id}`\n\n"
                f"Branch: `{tool_scope.get('branch', '')}`\n\n"
                "Approval authorizes the same execution scope as the original approved plan. "
                "No merge or protected-branch operation is permitted."
            ),
            approval_status="draft",
            artifact_metadata={"retry_of_run_id": str(original.id)},
        )
        session.add(approval_artifact)
        await session.flush()
        tool_scope["approved_tools"] = []

    retry = AgentRun(
        workspace_id=context.workspace_id,
        project_id=original.project_id,
        issue_id=original.issue_id,
        agent_definition_id=original.agent_definition_id,
        agent_slug=original.agent_slug or definition.slug,
        mode=("revise" if pull_request is not None else original.mode),
        status=status_value,
        prompt=original.prompt,
        source_artifact_id=original.source_artifact_id,
        approval_artifact_id=approval_artifact.id if approval_artifact is not None else None,
        pull_request_id=original.pull_request_id,
        retry_of_run_id=original.id,
        parent_run_id=original.parent_run_id,
        plan_snapshot=original.plan_snapshot,
        plan_content_hash=original.plan_content_hash,
        tool_scope=tool_scope,
        budget=dict(original.budget or {}),
    )
    session.add(retry)
    await session.flush()
    if approval_artifact is not None:
        approval_artifact.run_id = retry.id
    session.add(
        RunEvent(
            run_id=retry.id,
            sequence=1,
            type="run.awaiting_approval" if status_value == "awaiting_approval" else "run.queued",
            payload={
                "retry_of_run_id": str(original.id),
                "approval_artifact_id": str(approval_artifact.id)
                if approval_artifact is not None
                else None,
            },
        )
    )
    await session.commit()
    await session.refresh(retry)
    return retry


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


@router.get("/agent-runs/{run_id}/usage", response_model=list[RunUsageEventRead])
async def list_run_usage(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[RunUsageEvent]:
    await read_agent_run(run_id, session, context)
    result = await session.scalars(
        select(RunUsageEvent).where(RunUsageEvent.run_id == run_id).order_by(RunUsageEvent.sequence)
    )
    return list(result.all())


@router.get("/agent-runs/{run_id}/artifacts", response_model=list[ArtifactRead])
async def list_run_artifacts(
    run_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[Artifact]:
    await read_agent_run(run_id, session, context)
    result = await session.scalars(
        select(Artifact).where(Artifact.run_id == run_id).order_by(Artifact.created_at)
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


@router.get("/inbox", response_model=list[InboxItem])
async def list_inbox(
    session: SessionDep,
    context: ContextDep,
    limit: int = 100,
) -> list[InboxItem]:
    items: list[InboxItem] = []
    proposals = (
        await session.scalars(
            select(Proposal)
            .where(
                Proposal.workspace_id == context.workspace_id,
                Proposal.status == "pending",
            )
            .order_by(Proposal.created_at.desc())
            .limit(30)
        )
    ).all()
    for proposal in proposals:
        items.append(
            InboxItem(
                id=f"proposal:{proposal.id}",
                kind="proposal_approval",
                title="Project plan ready for review",
                description=proposal.summary or "A project changeset is awaiting approval.",
                severity="warning",
                created_at=proposal.created_at,
                project_id=proposal.project_id,
                proposal_id=proposal.id,
                action_url=f"/projects/{proposal.project_id}",
            )
        )

    artifacts = (
        await session.scalars(
            select(Artifact)
            .where(
                Artifact.workspace_id == context.workspace_id,
                Artifact.kind.in_(["implementation_plan", "continuation_plan"]),
                Artifact.approval_status == "draft",
            )
            .order_by(Artifact.created_at.desc())
            .limit(30)
        )
    ).all()
    for artifact in artifacts:
        continuation = artifact.kind == "continuation_plan"
        items.append(
            InboxItem(
                id=f"artifact:{artifact.id}",
                kind="continuation_approval" if continuation else "plan_approval",
                title="Continuation approval required"
                if continuation
                else "Implementation plan ready for review",
                description=artifact.name,
                severity="warning",
                created_at=artifact.created_at,
                issue_id=artifact.issue_id,
                run_id=artifact.run_id,
                artifact_id=artifact.id,
                action_url=f"/runs/{artifact.run_id}" if artifact.run_id else "/runs",
            )
        )

    failed_runs = (
        await session.scalars(
            select(AgentRun)
            .where(
                AgentRun.workspace_id == context.workspace_id,
                AgentRun.status.in_(["failed", "timed_out"]),
            )
            .order_by(AgentRun.created_at.desc())
            .limit(30)
        )
    ).all()
    for run in failed_runs:
        items.append(
            InboxItem(
                id=f"run:{run.id}",
                kind="run_failed",
                title=f"{run.mode} run {run.status.replace('_', ' ')}",
                description=run.error or "Inspect the run for failure details.",
                severity="error",
                created_at=run.completed_at or run.created_at,
                project_id=run.project_id,
                issue_id=run.issue_id,
                run_id=run.id,
                action_url=f"/runs/{run.id}",
            )
        )

    feedback_rows = (
        await session.execute(
            select(PullRequestFeedback, ExternalPullRequest)
            .join(
                ExternalPullRequest,
                ExternalPullRequest.id == PullRequestFeedback.pull_request_id,
            )
            .where(
                PullRequestFeedback.workspace_id == context.workspace_id,
                ExternalPullRequest.state == "open",
            )
            .order_by(PullRequestFeedback.created_at.desc())
            .limit(30)
        )
    ).all()
    for feedback, pull_request in feedback_rows:
        items.append(
            InboxItem(
                id=f"feedback:{feedback.id}",
                kind="pull_request_feedback",
                title=f"New feedback on PR #{pull_request.number}",
                description=feedback.body[:500] or f"{feedback.kind} by {feedback.author}",
                severity="info",
                created_at=feedback.provider_created_at or feedback.created_at,
                project_id=pull_request.project_id,
                issue_id=pull_request.issue_id,
                run_id=pull_request.run_id,
                pull_request_id=pull_request.id,
                action_url=(
                    f"/projects/{pull_request.project_id}/issues/{pull_request.issue_id}"
                    if pull_request.project_id and pull_request.issue_id
                    else "/inbox"
                ),
            )
        )

    completed_executions = (
        await session.scalars(
            select(AgentRun)
            .where(
                AgentRun.workspace_id == context.workspace_id,
                AgentRun.mode.in_(["execute", "revise"]),
                AgentRun.status == "succeeded",
                AgentRun.pull_request_id.is_not(None),
            )
            .order_by(AgentRun.completed_at.desc())
            .limit(20)
        )
    ).all()
    for run in completed_executions:
        items.append(
            InboxItem(
                id=f"completed:{run.id}",
                kind="execution_completed",
                title="Agent execution ready for review",
                description=run.response[:500] or "The pull request was updated.",
                severity="success",
                created_at=run.completed_at or run.created_at,
                project_id=run.project_id,
                issue_id=run.issue_id,
                run_id=run.id,
                pull_request_id=run.pull_request_id,
                action_url=f"/runs/{run.id}",
            )
        )

    items.sort(key=lambda item: item.created_at, reverse=True)
    return items[: min(max(limit, 1), 200)]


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
