from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError

from control_center.api.deps import ContextDep, SessionDep, require_roles
from control_center.models import (
    ActivityEvent,
    AgentRun,
    Approval,
    Artifact,
    Deliverable,
    ExternalJob,
    ExternalPullRequest,
    ExternalPullRequestCheck,
    Issue,
    Milestone,
    Project,
    ProjectResourceLink,
    Proposal,
    PullRequestFeedback,
    RunEvent,
    RunUsageEvent,
    ToolInvocation,
    WorkflowState,
)
from control_center.schemas import (
    BoardRead,
    DeliverableCreate,
    DeliverableRead,
    DeliverableUpdate,
    IssuePullRequestSummary,
    IssueRead,
    MilestoneCreate,
    MilestoneRead,
    MilestoneUpdate,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
    WorkflowStateRead,
)
from control_center.services.work import get_project, list_project_issues

router = APIRouter(prefix="/projects", tags=["projects"])


async def _delete_project_records(session, project: Project) -> None:
    """Delete project-owned rows explicitly so cleanup also works without FK cascades."""
    issue_ids = select(Issue.id).where(Issue.project_id == project.id)
    deliverable_ids = select(Deliverable.id).where(Deliverable.project_id == project.id)
    run_filter = or_(
        AgentRun.project_id == project.id,
        AgentRun.issue_id.in_(issue_ids),
    )
    run_ids = select(AgentRun.id).where(run_filter)
    proposal_ids = select(Proposal.id).where(Proposal.project_id == project.id)
    pull_request_filter = or_(
        ExternalPullRequest.project_id == project.id,
        ExternalPullRequest.issue_id.in_(issue_ids),
    )
    pull_request_ids = select(ExternalPullRequest.id).where(pull_request_filter)
    external_job_filter = or_(
        ExternalJob.project_id == project.id,
        ExternalJob.issue_id.in_(issue_ids),
    )

    await session.execute(
        delete(Approval).where(Approval.proposal_id.in_(proposal_ids))
    )
    await session.execute(delete(Proposal).where(Proposal.project_id == project.id))
    await session.execute(delete(ExternalJob).where(external_job_filter))
    await session.execute(
        delete(ExternalPullRequestCheck).where(
            ExternalPullRequestCheck.pull_request_id.in_(pull_request_ids)
        )
    )
    await session.execute(
        delete(PullRequestFeedback).where(
            PullRequestFeedback.pull_request_id.in_(pull_request_ids)
        )
    )
    await session.execute(
        delete(ExternalPullRequest).where(pull_request_filter)
    )
    await session.execute(delete(RunEvent).where(RunEvent.run_id.in_(run_ids)))
    await session.execute(
        delete(RunUsageEvent).where(RunUsageEvent.run_id.in_(run_ids))
    )
    await session.execute(
        delete(ToolInvocation).where(ToolInvocation.run_id.in_(run_ids))
    )
    await session.execute(
        delete(Artifact).where(
            or_(
                Artifact.issue_id.in_(issue_ids),
                Artifact.deliverable_id.in_(deliverable_ids),
                Artifact.run_id.in_(run_ids),
            )
        )
    )
    await session.execute(
        delete(ActivityEvent).where(
            or_(
                ActivityEvent.project_id == project.id,
                ActivityEvent.issue_id.in_(issue_ids),
            )
        )
    )
    await session.execute(
        delete(ProjectResourceLink).where(ProjectResourceLink.project_id == project.id)
    )
    await session.execute(delete(Issue).where(Issue.project_id == project.id))
    await session.execute(
        delete(Deliverable).where(Deliverable.project_id == project.id)
    )
    await session.execute(delete(Milestone).where(Milestone.project_id == project.id))
    await session.execute(delete(AgentRun).where(run_filter))
    await session.delete(project)


@router.get("", response_model=list[ProjectRead])
async def list_projects(session: SessionDep, context: ContextDep) -> list[Project]:
    result = await session.scalars(
        select(Project)
        .where(Project.workspace_id == context.workspace_id)
        .order_by(Project.updated_at.desc())
    )
    return list(result.all())


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    session: SessionDep,
    context: ContextDep,
) -> Project:
    project = Project(workspace_id=context.workspace_id,
                      **payload.model_dump())
    session.add(project)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="Project key already exists") from exc
    session.add(
        ActivityEvent(
            workspace_id=context.workspace_id,
            project_id=project.id,
            actor_type="user",
            actor_id=str(context.user_id),
            event_type="project.created",
            payload={"name": project.name, "key": project.key},
        )
    )
    await session.commit()
    await session.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectRead)
async def read_project(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> Project:
    return await get_project(session, context.workspace_id, project_id)


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    session: SessionDep,
    context: ContextDep,
) -> Project:
    project = await get_project(session, context.workspace_id, project_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    await session.commit()
    await session.refresh(project)
    return project


@router.get("/{project_id}/milestones", response_model=list[MilestoneRead])
async def list_milestones(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[Milestone]:
    await get_project(session, context.workspace_id, project_id)
    result = await session.scalars(
        select(Milestone)
        .where(Milestone.project_id == project_id)
        .order_by(Milestone.position, Milestone.created_at)
    )
    return list(result.all())


@router.post(
    "/{project_id}/milestones",
    response_model=MilestoneRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_milestone(
    project_id: uuid.UUID,
    payload: MilestoneCreate,
    session: SessionDep,
    context: ContextDep,
) -> Milestone:
    await get_project(session, context.workspace_id, project_id)
    milestone = Milestone(project_id=project_id, **payload.model_dump())
    session.add(milestone)
    await session.commit()
    await session.refresh(milestone)
    return milestone


@router.patch(
    "/{project_id}/milestones/{milestone_id}",
    response_model=MilestoneRead,
)
async def update_milestone(
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    payload: MilestoneUpdate,
    session: SessionDep,
    context: ContextDep,
) -> Milestone:
    await get_project(session, context.workspace_id, project_id)
    milestone = await session.scalar(
        select(Milestone).where(
            Milestone.id == milestone_id,
            Milestone.project_id == project_id,
        )
    )
    if milestone is None:
        raise HTTPException(status_code=404, detail="Milestone not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(milestone, key, value)
    await session.commit()
    await session.refresh(milestone)
    return milestone


@router.get("/{project_id}/deliverables", response_model=list[DeliverableRead])
async def list_deliverables(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[Deliverable]:
    await get_project(session, context.workspace_id, project_id)
    result = await session.scalars(
        select(Deliverable)
        .where(Deliverable.project_id == project_id)
        .order_by(Deliverable.position, Deliverable.created_at)
    )
    return list(result.all())


@router.post(
    "/{project_id}/deliverables",
    response_model=DeliverableRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_deliverable(
    project_id: uuid.UUID,
    payload: DeliverableCreate,
    session: SessionDep,
    context: ContextDep,
) -> Deliverable:
    await get_project(session, context.workspace_id, project_id)
    if payload.milestone_id is not None:
        milestone = await session.scalar(
            select(Milestone).where(
                Milestone.id == payload.milestone_id,
                Milestone.project_id == project_id,
            )
        )
        if milestone is None:
            raise HTTPException(
                status_code=422,
                detail="Milestone does not belong to project",
            )
    deliverable = Deliverable(project_id=project_id, **payload.model_dump())
    session.add(deliverable)
    await session.commit()
    await session.refresh(deliverable)
    return deliverable


@router.patch(
    "/{project_id}/deliverables/{deliverable_id}",
    response_model=DeliverableRead,
)
async def update_deliverable(
    project_id: uuid.UUID,
    deliverable_id: uuid.UUID,
    payload: DeliverableUpdate,
    session: SessionDep,
    context: ContextDep,
) -> Deliverable:
    await get_project(session, context.workspace_id, project_id)
    deliverable = await session.scalar(
        select(Deliverable).where(
            Deliverable.id == deliverable_id,
            Deliverable.project_id == project_id,
        )
    )
    if deliverable is None:
        raise HTTPException(status_code=404, detail="Deliverable not found")
    changes = payload.model_dump(exclude_unset=True)
    milestone_id = changes.get("milestone_id")
    if milestone_id is not None:
        milestone = await session.scalar(
            select(Milestone).where(
                Milestone.id == milestone_id,
                Milestone.project_id == project_id,
            )
        )
        if milestone is None:
            raise HTTPException(
                status_code=422,
                detail="Milestone does not belong to project",
            )
    for key, value in changes.items():
        setattr(deliverable, key, value)
    await session.commit()
    await session.refresh(deliverable)
    return deliverable


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles("owner", "admin"))],
)
async def delete_project(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> None:
    project = await get_project(session, context.workspace_id, project_id)
    await _delete_project_records(session, project)
    session.add(
        ActivityEvent(
            workspace_id=context.workspace_id,
            project_id=None,
            actor_type="user",
            actor_id=str(context.user_id),
            event_type="project.deleted",
            payload={
                "project_id": str(project.id),
                "key": project.key,
                "name": project.name,
            },
        )
    )
    await session.commit()


@router.get("/{project_id}/board", response_model=BoardRead)
async def read_board(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> BoardRead:
    project = await get_project(session, context.workspace_id, project_id)
    states = await session.scalars(
        select(WorkflowState)
        .where(WorkflowState.workspace_id == context.workspace_id)
        .order_by(WorkflowState.position)
    )
    issues = await list_project_issues(session, project_id)
    pull_requests = (
        await session.scalars(
            select(ExternalPullRequest)
            .where(
                ExternalPullRequest.project_id == project_id,
                ExternalPullRequest.issue_id.is_not(None),
            )
            .order_by(ExternalPullRequest.updated_at.desc())
        )
    ).all()
    return BoardRead(
        project=ProjectRead.model_validate(project),
        states=[WorkflowStateRead.model_validate(state) for state in states],
        issues=[IssueRead.model_validate(issue) for issue in issues],
        pull_requests=[
            IssuePullRequestSummary(
                issue_id=pull_request.issue_id,
                id=pull_request.id,
                number=pull_request.number,
                url=pull_request.url,
                state=pull_request.state,
                is_draft=pull_request.is_draft,
                merged=pull_request.merged,
                checks_status=pull_request.checks_status,
                review_status=pull_request.review_status,
            )
            for pull_request in pull_requests
            if pull_request.issue_id is not None
        ],
    )
