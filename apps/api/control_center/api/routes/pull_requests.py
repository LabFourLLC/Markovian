from __future__ import annotations

import hashlib
import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import or_, select

from control_center.api.deps import ContextDep, SessionDep
from control_center.config import get_settings
from control_center.models import (
    AgentDefinition,
    AgentRun,
    Artifact,
    ExternalPullRequest,
    ExternalPullRequestCheck,
    PullRequestFeedback,
    RunEvent,
)
from control_center.schemas import (
    AgentRunRead,
    ArtifactRead,
    ExternalPullRequestRead,
    PullRequestCheckRead,
    PullRequestContinuationCreate,
    PullRequestContinuationRead,
    PullRequestFeedbackRead,
)
from control_center.services.pull_requests import (
    adopt_legacy_pull_request_artifacts,
    sync_pull_request,
)
from control_center.services.work import get_issue, get_project

router = APIRouter(tags=["pull-requests"])


async def get_pull_request(
    session, workspace_id: uuid.UUID, pull_request_id: uuid.UUID
) -> ExternalPullRequest:
    pull_request = await session.scalar(
        select(ExternalPullRequest).where(
            ExternalPullRequest.id == pull_request_id,
            ExternalPullRequest.workspace_id == workspace_id,
        )
    )
    if pull_request is None:
        raise HTTPException(status_code=404, detail="Pull request not found")
    return pull_request


@router.get("/issues/{issue_id}/pull-requests", response_model=list[ExternalPullRequestRead])
async def list_issue_pull_requests(
    issue_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[ExternalPullRequest]:
    await get_issue(session, context.workspace_id, issue_id)
    await adopt_legacy_pull_request_artifacts(
        session,
        workspace_id=context.workspace_id,
        issue_id=issue_id,
    )
    await session.commit()
    result = await session.scalars(
        select(ExternalPullRequest)
        .where(ExternalPullRequest.issue_id == issue_id)
        .order_by(ExternalPullRequest.created_at.desc())
    )
    return list(result.all())


@router.get("/projects/{project_id}/pull-requests", response_model=list[ExternalPullRequestRead])
async def list_project_pull_requests(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[ExternalPullRequest]:
    await get_project(session, context.workspace_id, project_id)
    result = await session.scalars(
        select(ExternalPullRequest)
        .where(
            ExternalPullRequest.project_id == project_id,
            ExternalPullRequest.workspace_id == context.workspace_id,
        )
        .order_by(ExternalPullRequest.updated_at.desc())
    )
    return list(result.all())


@router.get("/pull-requests/{pull_request_id}", response_model=ExternalPullRequestRead)
async def read_pull_request(
    pull_request_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ExternalPullRequest:
    return await get_pull_request(session, context.workspace_id, pull_request_id)


@router.get("/pull-requests/{pull_request_id}/checks", response_model=list[PullRequestCheckRead])
async def list_pull_request_checks(
    pull_request_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[ExternalPullRequestCheck]:
    await get_pull_request(session, context.workspace_id, pull_request_id)
    result = await session.scalars(
        select(ExternalPullRequestCheck)
        .where(ExternalPullRequestCheck.pull_request_id == pull_request_id)
        .order_by(ExternalPullRequestCheck.name)
    )
    return list(result.all())


@router.get(
    "/pull-requests/{pull_request_id}/feedback",
    response_model=list[PullRequestFeedbackRead],
)
async def list_pull_request_feedback(
    pull_request_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[PullRequestFeedback]:
    await get_pull_request(session, context.workspace_id, pull_request_id)
    result = await session.scalars(
        select(PullRequestFeedback)
        .where(PullRequestFeedback.pull_request_id == pull_request_id)
        .order_by(PullRequestFeedback.provider_created_at, PullRequestFeedback.created_at)
    )
    return list(result.all())


@router.post("/pull-requests/{pull_request_id}/sync", response_model=ExternalPullRequestRead)
async def sync_pull_request_now(
    pull_request_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ExternalPullRequest:
    pull_request = await get_pull_request(session, context.workspace_id, pull_request_id)
    try:
        await sync_pull_request(session, pull_request)
        await session.commit()
    except Exception as exc:
        await session.rollback()
        raise HTTPException(status_code=502, detail=f"Pull-request sync failed: {exc}") from exc
    await session.refresh(pull_request)
    return pull_request


@router.post(
    "/pull-requests/{pull_request_id}/continuations",
    response_model=PullRequestContinuationRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_pull_request_continuation(
    pull_request_id: uuid.UUID,
    payload: PullRequestContinuationCreate,
    session: SessionDep,
    context: ContextDep,
) -> PullRequestContinuationRead:
    pull_request = await get_pull_request(session, context.workspace_id, pull_request_id)
    if pull_request.issue_id is None:
        raise HTTPException(status_code=409, detail="Pull request is not linked to an issue")
    if pull_request.state != "open" or pull_request.merged:
        raise HTTPException(status_code=409, detail="Only an open pull request can be continued")

    selected = list(
        (
            await session.scalars(
                select(PullRequestFeedback).where(
                    PullRequestFeedback.pull_request_id == pull_request.id,
                    PullRequestFeedback.id.in_(payload.feedback_ids),
                )
            )
        ).all()
    )
    if len(selected) != len(set(payload.feedback_ids)):
        raise HTTPException(status_code=422, detail="Feedback does not belong to this pull request")

    failed_checks = list(
        (
            await session.scalars(
                select(ExternalPullRequestCheck).where(
                    ExternalPullRequestCheck.pull_request_id == pull_request.id,
                    ExternalPullRequestCheck.status == "completed",
                    or_(
                        ExternalPullRequestCheck.conclusion.is_(None),
                        ExternalPullRequestCheck.conclusion.not_in(
                            ["success", "neutral", "skipped"]
                        ),
                    ),
                )
            )
        ).all()
    )
    if not selected and not failed_checks:
        raise HTTPException(
            status_code=422,
            detail="Select feedback or synchronize a failing check before continuing",
        )

    source_run = await session.get(AgentRun, pull_request.run_id) if pull_request.run_id else None
    plan = None
    if source_run is not None and source_run.source_artifact_id is not None:
        plan = await session.get(Artifact, source_run.source_artifact_id)
    if plan is None:
        plan = await session.scalar(
            select(Artifact)
            .where(
                Artifact.issue_id == pull_request.issue_id,
                Artifact.kind == "implementation_plan",
                Artifact.approval_status == "approved",
            )
            .order_by(Artifact.approved_at.desc())
            .limit(1)
        )
    if plan is None or plan.approval_status != "approved":
        raise HTTPException(
            status_code=409,
            detail="The originating implementation plan is no longer approved",
        )

    definition = await session.scalar(
        select(AgentDefinition)
        .where(
            AgentDefinition.workspace_id == context.workspace_id,
            AgentDefinition.slug == "software-engineer",
        )
        .order_by(AgentDefinition.revision.desc())
        .limit(1)
    )
    if definition is None or not definition.is_active:
        raise HTTPException(status_code=409, detail="Software Engineer is not available")

    feedback_snapshots = [
        {
            "id": str(item.id),
            "kind": item.kind,
            "author": item.author,
            "body": item.body[:8000],
            "url": item.url,
            "path": item.path,
            "line": item.line,
        }
        for item in selected
    ]
    check_snapshots = [
        {
            "id": str(item.id),
            "name": item.name,
            "conclusion": item.conclusion,
            "url": item.url,
        }
        for item in failed_checks
    ]
    content_lines = [
        f"# Address feedback on PR #{pull_request.number}",
        "",
        f"Repository branch: `{pull_request.head_branch}` → `{pull_request.base_branch}`",
        f"Pull request: {pull_request.url}",
        "",
        "## Requested outcome",
        payload.prompt,
        "",
        "## Selected feedback",
    ]
    if feedback_snapshots:
        for item in feedback_snapshots:
            location = f" ({item['path']}:{item['line']})" if item.get("path") else ""
            content_lines.extend(
                [f"### {item['kind']} by {item['author'] or 'unknown'}{location}", item["body"]]
            )
    else:
        content_lines.append("No review comments selected; address the failing checks below.")
    if check_snapshots:
        content_lines.extend(["", "## Failing checks"])
        content_lines.extend(
            f"- {item['name']}: {item['conclusion'] or 'failed'} ({item['url']})"
            for item in check_snapshots
        )
    content_lines.extend(
        [
            "",
            "Approval authorizes edits and tests on the existing agent branch only. "
            "The control center will commit and push without force; it will not merge.",
        ]
    )

    artifact = Artifact(
        workspace_id=context.workspace_id,
        issue_id=pull_request.issue_id,
        kind="continuation_plan",
        name=f"PR #{pull_request.number} feedback continuation",
        content="\n".join(content_lines),
        approval_status="draft",
        artifact_metadata={
            "pull_request_id": str(pull_request.id),
            "feedback_ids": [str(item.id) for item in selected],
            "parent_run_id": str(pull_request.run_id) if pull_request.run_id else None,
        },
    )
    session.add(artifact)
    await session.flush()

    settings = get_settings()
    budget = (
        dict(source_run.budget or {})
        if source_run is not None and source_run.budget
        else {
            "max_total_tokens": settings.agent_run_max_total_tokens,
            "max_cost_usd": settings.agent_run_max_cost_usd,
        }
    )
    plan_hash = hashlib.sha256(plan.content.encode("utf-8")).hexdigest()
    run = AgentRun(
        workspace_id=context.workspace_id,
        project_id=pull_request.project_id,
        issue_id=pull_request.issue_id,
        agent_definition_id=definition.id,
        agent_slug=definition.slug,
        mode="revise",
        status="awaiting_approval",
        prompt=payload.prompt,
        source_artifact_id=plan.id,
        approval_artifact_id=artifact.id,
        pull_request_id=pull_request.id,
        parent_run_id=pull_request.run_id,
        plan_snapshot=plan.content,
        plan_content_hash=plan_hash,
        budget=budget,
        tool_scope={
            "branch": pull_request.head_branch,
            "approved_tools": [],
            "feedback": feedback_snapshots,
            "check_failures": check_snapshots,
        },
    )
    session.add(run)
    await session.flush()
    artifact.run_id = run.id
    session.add(
        RunEvent(
            run_id=run.id,
            sequence=1,
            type="run.awaiting_approval",
            payload={
                "approval_artifact_id": str(artifact.id),
                "pull_request_id": str(pull_request.id),
            },
        )
    )
    await session.commit()
    await session.refresh(run)
    await session.refresh(artifact)
    return PullRequestContinuationRead(
        run=AgentRunRead.model_validate(run),
        approval_artifact=ArtifactRead.model_validate(artifact),
    )
