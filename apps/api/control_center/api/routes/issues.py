from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from control_center.api.deps import ContextDep, SessionDep
from control_center.config import get_settings
from control_center.experiments.service import (
    resolve_experiment_spec_provenance,
)
from control_center.experiments.spec import (
    parse_experiment_spec,
    parse_experiment_suite,
)
from control_center.experiments.suites import resolve_suite_provenance
from control_center.models import (
    ActivityEvent,
    AgentDefinition,
    AgentRun,
    Artifact,
    Issue,
    RunEvent,
)
from control_center.schemas import (
    AgentRunRead,
    ArtifactDecision,
    ArtifactRead,
    ArtifactUpdate,
    IssueCreate,
    IssueRead,
    IssueUpdate,
    PlanRevisionCreate,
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
    if artifact.kind not in {
        "implementation_plan",
        "experiment_spec",
        "experiment_suite",
    }:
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
    if artifact.kind == "experiment_suite" and "content" in changes:
        try:
            suite = parse_experiment_suite(changes["content"])
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid experiment suite: {exc}") from exc
        artifact.artifact_metadata = {
            **artifact.artifact_metadata,
            "spec_hash": suite.spec_hash(),
            "case_count": len(suite.cases),
            "comparison_metric": suite.comparison.metric_key,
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


@router.post(
    "/artifacts/{artifact_id}/revisions",
    response_model=AgentRunRead,
    status_code=status.HTTP_201_CREATED,
)
async def revise_implementation_plan(
    artifact_id: uuid.UUID,
    payload: PlanRevisionCreate,
    session: SessionDep,
    context: ContextDep,
) -> AgentRun:
    artifact = await session.scalar(
        select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == context.workspace_id,
        )
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    if artifact.kind != "implementation_plan":
        raise HTTPException(status_code=409, detail="Only implementation plans can be revised")
    if artifact.approval_status not in {"draft", "rejected"}:
        raise HTTPException(
            status_code=409,
            detail="Approved plans are stable; edit the plan to make changes",
        )
    if artifact.issue_id is None:
        raise HTTPException(status_code=409, detail="The plan is not linked to an issue")
    feedback = payload.feedback.strip()
    if not feedback:
        raise HTTPException(status_code=422, detail="Feedback cannot be empty")

    issue = await get_issue(session, context.workspace_id, artifact.issue_id)
    definition = await session.scalar(
        select(AgentDefinition)
        .where(
            AgentDefinition.workspace_id == context.workspace_id,
            AgentDefinition.slug == "software-engineer",
            AgentDefinition.is_active.is_(True),
        )
        .order_by(AgentDefinition.revision.desc())
        .limit(1)
    )
    if definition is None:
        raise HTTPException(status_code=409, detail="Software Engineer is not available")

    settings = get_settings()
    run = AgentRun(
        workspace_id=context.workspace_id,
        project_id=issue.project_id,
        issue_id=issue.id,
        agent_definition_id=definition.id,
        agent_slug=definition.slug,
        mode="plan",
        prompt=(
            "Revise the implementation plan using the reviewer feedback and "
            f"additional context below.\n\n{feedback}"
        ),
        status="queued",
        source_artifact_id=artifact.id,
        parent_run_id=artifact.run_id,
        plan_snapshot=artifact.content,
        plan_content_hash=hashlib.sha256(artifact.content.encode("utf-8")).hexdigest(),
        tool_scope={
            "plan_revision": True,
            "base_plan_artifact_id": str(artifact.id),
            "plan_feedback": feedback,
        },
        budget={
            "max_total_tokens": settings.agent_run_max_total_tokens,
            "max_cost_usd": settings.agent_run_max_cost_usd,
        },
    )
    session.add(run)
    await session.flush()
    session.add(
        ActivityEvent(
            workspace_id=context.workspace_id,
            project_id=issue.project_id,
            issue_id=issue.id,
            actor_type="user",
            actor_id=str(context.user_id),
            event_type="implementation_plan.revision_requested",
            payload={
                "artifact_id": str(artifact.id),
                "run_id": str(run.id),
                "feedback": feedback,
            },
        )
    )
    await session.commit()
    await session.refresh(run)
    return run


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
        "experiment_suite",
    }:
        raise HTTPException(status_code=409, detail="This artifact type cannot be approved")
    if artifact.approval_status != "draft":
        raise HTTPException(status_code=409, detail="Artifact has already been decided")

    approved = payload.decision == "approve"
    if approved and artifact.kind == "experiment_spec":
        try:
            spec = await resolve_experiment_spec_provenance(
                session,
                workspace_id=context.workspace_id,
                issue_id=artifact.issue_id,
                spec=parse_experiment_spec(artifact.content),
                hf_connection_id=payload.hf_connection_id,
            )
        except Exception as exc:
            await session.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Unable to resolve experiment provenance: {exc}",
            ) from exc
        artifact.content = spec.canonical_json()
        artifact.artifact_metadata = {
            **artifact.artifact_metadata,
            "spec_hash": spec.spec_hash(),
            "source_type": spec.source.type,
            "resolved_commit_sha": spec.source.resolved_commit_sha,
        }
    if approved and artifact.kind == "experiment_suite":
        try:
            suite = await resolve_suite_provenance(
                session,
                artifact=artifact,
                hf_connection_id=payload.hf_connection_id,
            )
        except Exception as exc:
            await session.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Unable to resolve experiment suite provenance: {exc}",
            ) from exc
        artifact.artifact_metadata = {
            **artifact.artifact_metadata,
            "spec_hash": suite.spec_hash(),
            "case_count": len(suite.cases),
            "comparison_metric": suite.comparison.metric_key,
        }
    artifact.approval_status = "approved" if approved else "rejected"
    artifact.approved_by = context.user_id
    artifact.approved_at = datetime.now(UTC)
    if payload.note:
        artifact.artifact_metadata = {
            **artifact.artifact_metadata,
            "approval_note": payload.note,
        }

    decision_history = list(artifact.artifact_metadata.get("approval_history") or [])
    decision_history.append(
        {
            "decision": "approved" if approved else "rejected",
            "actor_user_id": str(context.user_id),
            "content_hash": hashlib.sha256(artifact.content.encode("utf-8")).hexdigest(),
            "spec_hash": artifact.artifact_metadata.get("spec_hash"),
            "note": payload.note,
            "created_at": datetime.now(UTC).isoformat(),
        }
    )
    artifact.artifact_metadata = {
        **artifact.artifact_metadata,
        "approval_history": decision_history,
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
