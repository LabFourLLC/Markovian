from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from control_center.api.deps import ContextDep, SessionDep
from control_center.experiments.spec import parse_experiment_spec
from control_center.models import ActivityEvent, AgentRun, Artifact, Issue, RunEvent
from control_center.schemas import (
    ArtifactDecision,
    ArtifactRead,
    ArtifactUpdate,
    IssueCreate,
    IssueRead,
    IssueUpdate,
)
from control_center.services.work import (
    create_issue,
    get_issue,
    get_project,
    validate_issue_links,
    validate_state,
)

router = APIRouter(tags=["issues"])


@router.post(
    "/projects/{project_id}/issues",
    response_model=IssueRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_project_issue(
    project_id: uuid.UUID,
    payload: IssueCreate,
    session: SessionDep,
    context: ContextDep,
) -> Issue:
    project = await get_project(session, context.workspace_id, project_id)
    issue = await create_issue(
        session,
        project=project,
        title=payload.title,
        description=payload.description,
        state_id=payload.state_id,
        milestone_id=payload.milestone_id,
        deliverable_id=payload.deliverable_id,
        priority=payload.priority,
        estimate=payload.estimate,
    )
    await session.commit()
    await session.refresh(issue)
    return issue


@router.get("/issues/{issue_id}", response_model=IssueRead)
async def read_issue(
    issue_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> Issue:
    return await get_issue(session, context.workspace_id, issue_id)


@router.get("/issues/{issue_id}/artifacts", response_model=list[ArtifactRead])
async def list_issue_artifacts(
    issue_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[Artifact]:
    await get_issue(session, context.workspace_id, issue_id)
    result = await session.scalars(
        select(Artifact).where(Artifact.issue_id == issue_id).order_by(Artifact.created_at.desc())
    )
    return list(result.all())


@router.patch("/artifacts/{artifact_id}", response_model=ArtifactRead)
async def update_artifact(
    artifact_id: uuid.UUID,
    payload: ArtifactUpdate,
    session: SessionDep,
    context: ContextDep,
) -> Artifact:
    artifact = await session.scalar(
        select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == context.workspace_id,
        )
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    if artifact.kind not in {"implementation_plan", "experiment_spec"}:
        raise HTTPException(status_code=409, detail="This artifact type is not editable")
    changes = payload.model_dump(exclude_unset=True)
    if artifact.kind == "experiment_spec" and "content" in changes:
        try:
            spec = parse_experiment_spec(changes["content"])
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid experiment spec: {exc}") from exc
        artifact.artifact_metadata = {
            **artifact.artifact_metadata,
            "spec_hash": spec.spec_hash(),
            "source_type": spec.source.type,
        }
    for key, value in changes.items():
        setattr(artifact, key, value)
    if changes:
        artifact.approval_status = "draft"
        artifact.approved_by = None
        artifact.approved_at = None
    await session.commit()
    await session.refresh(artifact)
    return artifact


@router.post("/artifacts/{artifact_id}/decision", response_model=ArtifactRead)
async def decide_artifact(
    artifact_id: uuid.UUID,
    payload: ArtifactDecision,
    session: SessionDep,
    context: ContextDep,
) -> Artifact:
    artifact = await session.scalar(
        select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == context.workspace_id,
        )
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    if artifact.kind not in {
        "implementation_plan",
        "continuation_plan",
        "experiment_spec",
    }:
        raise HTTPException(status_code=409, detail="This artifact type cannot be approved")
    if artifact.approval_status != "draft":
        raise HTTPException(status_code=409, detail="Artifact has already been decided")

    approved = payload.decision == "approve"
    if approved and artifact.kind == "experiment_spec":
        try:
            spec = parse_experiment_spec(artifact.content)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid experiment spec: {exc}") from exc
        artifact.artifact_metadata = {
            **artifact.artifact_metadata,
            "spec_hash": spec.spec_hash(),
            "source_type": spec.source.type,
        }
    artifact.approval_status = "approved" if approved else "rejected"
    artifact.approved_by = context.user_id
    artifact.approved_at = datetime.now(UTC)
    if payload.note:
        artifact.artifact_metadata = {
            **artifact.artifact_metadata,
            "approval_note": payload.note,
        }

    if artifact.kind == "continuation_plan":
        run = await session.scalar(
            select(AgentRun).where(
                AgentRun.workspace_id == context.workspace_id,
                AgentRun.approval_artifact_id == artifact.id,
            )
        )
        if run is None or run.status != "awaiting_approval":
            raise HTTPException(status_code=409, detail="Continuation run is not awaiting approval")
        if approved and run.source_artifact_id is not None:
            plan = await session.get(Artifact, run.source_artifact_id)
            if plan is None or plan.approval_status != "approved":
                raise HTTPException(
                    status_code=409,
                    detail="The source implementation plan is no longer approved",
                )
            current_hash = hashlib.sha256(plan.content.encode("utf-8")).hexdigest()
            if run.plan_content_hash and current_hash != run.plan_content_hash:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "The source implementation plan changed after continuation was requested"
                    ),
                )
        run.status = "queued" if approved else "cancelled"
        if not approved:
            run.completed_at = datetime.now(UTC)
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
                type="run.approved" if approved else "run.cancelled",
                payload={
                    "status": run.status,
                    "approval_artifact_id": str(artifact.id),
                    "actor_user_id": str(context.user_id),
                },
            )
        )
    await session.commit()
    await session.refresh(artifact)
    return artifact


@router.delete("/issues/{issue_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_issue(
    issue_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> Response:
    issue = await get_issue(session, context.workspace_id, issue_id)
    session.add(
        ActivityEvent(
            workspace_id=context.workspace_id,
            project_id=issue.project_id,
            issue_id=None,
            actor_type="user",
            actor_id=str(context.user_id),
            event_type="issue.deleted",
            payload={
                "issue_id": str(issue.id),
                "number": issue.number,
                "title": issue.title,
            },
        )
    )
    await session.delete(issue)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/issues/{issue_id}", response_model=IssueRead)
async def update_issue(
    issue_id: uuid.UUID,
    payload: IssueUpdate,
    session: SessionDep,
    context: ContextDep,
) -> Issue:
    issue = await get_issue(session, context.workspace_id, issue_id)
    changes = payload.model_dump(exclude_unset=True)

    if "state_id" in changes:
        state_id = changes["state_id"]
        if state_id is None:
            raise HTTPException(status_code=422, detail="Issue state cannot be null")
        await validate_state(session, context.workspace_id, state_id)
    milestone_id = changes.get("milestone_id", issue.milestone_id)
    deliverable_id = changes.get("deliverable_id", issue.deliverable_id)
    await validate_issue_links(session, issue.project_id, milestone_id, deliverable_id)

    for key, value in changes.items():
        setattr(issue, key, value)
    session.add(
        ActivityEvent(
            workspace_id=context.workspace_id,
            project_id=issue.project_id,
            issue_id=issue.id,
            actor_type="user",
            actor_id=str(context.user_id),
            event_type="issue.updated",
            payload={"fields": sorted(changes)},
        )
    )
    await session.commit()
    await session.refresh(issue)
    return issue
