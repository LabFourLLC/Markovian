from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.models import Deliverable, Milestone, Project
from control_center.services.work import create_issue


class CreateMilestoneOperation(BaseModel):
    type: Literal["create_milestone"]
    ref: str | None = None
    title: str = Field(min_length=1, max_length=240)
    description: str = ""
    due_date: date | None = None


class CreateDeliverableOperation(BaseModel):
    type: Literal["create_deliverable"]
    ref: str | None = None
    milestone_ref: str | None = None
    title: str = Field(min_length=1, max_length=240)
    description: str = ""
    acceptance_criteria: str = ""


class CreateIssueOperation(BaseModel):
    type: Literal["create_issue"]
    ref: str | None = None
    milestone_ref: str | None = None
    deliverable_ref: str | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    priority: Literal["none", "urgent", "high", "medium", "low"] = "none"
    estimate: int | None = Field(default=None, ge=0, le=1000)


ChangesetOperation = Annotated[
    CreateMilestoneOperation | CreateDeliverableOperation | CreateIssueOperation,
    Field(discriminator="type"),
]
_operations_adapter = TypeAdapter(list[ChangesetOperation])


def validate_operations(raw: list[dict]) -> list[ChangesetOperation]:
    operations = list(_operations_adapter.validate_python(raw))
    if len(operations) > 32:
        raise ValueError("A changeset can contain at most 32 operations")
    counts = {"create_milestone": 0,
              "create_deliverable": 0, "create_issue": 0}
    for operation in operations:
        counts[operation.type] += 1
    if counts["create_milestone"] > 4:
        raise ValueError("A changeset can contain at most 4 milestones")
    if counts["create_deliverable"] > 8:
        raise ValueError("A changeset can contain at most 8 deliverables")
    if counts["create_issue"] > 20:
        raise ValueError("A changeset can contain at most 20 issues")
    return operations


async def apply_operations(
    session: AsyncSession,
    *,
    project: Project,
    operations: list[ChangesetOperation],
) -> dict[str, int]:
    milestone_refs: dict[str, uuid.UUID] = {}
    deliverable_refs: dict[str, uuid.UUID] = {}
    counts = {"milestones": 0, "deliverables": 0, "issues": 0}

    for operation in operations:
        if isinstance(operation, CreateMilestoneOperation):
            milestone = Milestone(
                project_id=project.id,
                title=operation.title,
                description=operation.description,
                due_date=operation.due_date,
                position=counts["milestones"],
            )
            session.add(milestone)
            await session.flush()
            if operation.ref:
                milestone_refs[operation.ref] = milestone.id
            counts["milestones"] += 1

        elif isinstance(operation, CreateDeliverableOperation):
            milestone_id = None
            if operation.milestone_ref:
                milestone_id = milestone_refs.get(operation.milestone_ref)
                if milestone_id is None:
                    raise ValueError(
                        f"Unknown milestone_ref '{operation.milestone_ref}' in changeset"
                    )
            deliverable = Deliverable(
                project_id=project.id,
                milestone_id=milestone_id,
                title=operation.title,
                description=operation.description,
                acceptance_criteria=operation.acceptance_criteria,
                position=counts["deliverables"],
            )
            session.add(deliverable)
            await session.flush()
            if operation.ref:
                deliverable_refs[operation.ref] = deliverable.id
            counts["deliverables"] += 1

        elif isinstance(operation, CreateIssueOperation):
            milestone_id = None
            deliverable_id = None
            if operation.milestone_ref:
                milestone_id = milestone_refs.get(operation.milestone_ref)
                if milestone_id is None:
                    raise ValueError(
                        f"Unknown milestone_ref '{operation.milestone_ref}' in changeset"
                    )
            if operation.deliverable_ref:
                deliverable_id = deliverable_refs.get(
                    operation.deliverable_ref)
                if deliverable_id is None:
                    raise ValueError(
                        f"Unknown deliverable_ref '{operation.deliverable_ref}' in changeset"
                    )
            await create_issue(
                session,
                project=project,
                title=operation.title,
                description=operation.description,
                milestone_id=milestone_id,
                deliverable_id=deliverable_id,
                priority=operation.priority,
                estimate=operation.estimate,
            )
            counts["issues"] += 1

    return counts


def parse_agent_plan(text: str) -> tuple[str, list[ChangesetOperation]]:
    """Parse the planner's JSON contract, tolerating a Markdown code fence."""
    import json

    candidate = text.strip()
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        candidate = "\n".join(lines).strip()
    try:
        payload = json.loads(candidate)
        summary = str(payload.get("summary", "Agent-generated project plan"))
        operations = validate_operations(payload.get("operations", []))
    except (json.JSONDecodeError, ValidationError, AttributeError, TypeError) as exc:
        raise ValueError(
            f"Planner returned an invalid changeset: {exc}") from exc
    if not operations:
        raise ValueError("Planner returned no operations")
    return summary, list(operations)
