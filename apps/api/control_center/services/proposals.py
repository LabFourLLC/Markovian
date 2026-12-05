from __future__ import annotations

import uuid

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.models import ActivityEvent, Approval, Project, Proposal
from control_center.services.changesets import apply_operations, validate_operations
from control_center.services.work import get_project


async def get_proposal(
    session: AsyncSession, workspace_id: uuid.UUID, proposal_id: uuid.UUID
) -> Proposal:
    proposal = await session.scalar(
        select(Proposal).where(
            Proposal.id == proposal_id,
            Proposal.workspace_id == workspace_id,
        )
    )
    if proposal is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return proposal


async def decide_proposal(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    proposal_id: uuid.UUID,
    decision: str,
    reason: str = "",
) -> Proposal:
    proposal = await get_proposal(session, workspace_id, proposal_id)
    if proposal.status != "pending":
        raise HTTPException(
            status_code=409, detail="Proposal has already been decided")

    if decision == "reject":
        proposal.status = "rejected"
        session.add(
            Approval(
                proposal_id=proposal.id,
                decision="rejected",
                actor_user_id=user_id,
                reason=reason,
            )
        )
        await session.commit()
        await session.refresh(proposal)
        return proposal

    project = await get_project(session, workspace_id, proposal.project_id)
    try:
        operations = validate_operations(proposal.operations)
        counts = await apply_operations(session, project=project, operations=operations)
    except (ValidationError, ValueError) as exc:
        await session.rollback()
        raise HTTPException(
            status_code=422, detail=f"Invalid changeset: {exc}") from exc

    proposal.status = "applied"
    session.add(
        Approval(
            proposal_id=proposal.id,
            decision="approved",
            actor_user_id=user_id,
            reason=reason,
        )
    )
    session.add(
        ActivityEvent(
            workspace_id=workspace_id,
            project_id=project.id,
            actor_type="user",
            actor_id=str(user_id),
            event_type="proposal.applied",
            payload={"proposal_id": str(proposal.id), "counts": counts},
        )
    )
    await session.commit()
    await session.refresh(proposal)
    return proposal


async def get_project_for_proposal(
    session: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID
) -> Project:
    return await get_project(session, workspace_id, project_id)
