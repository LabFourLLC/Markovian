from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.agents.registry import load_agent_specs
from control_center.config import get_settings
from control_center.models import AgentDefinition, Membership, User, WorkflowState, Workspace
from control_center.services.auth import bootstrap_owner_from_environment

DEFAULT_STATES = [
    ("Backlog", "backlog", "#94a3b8"),
    ("Todo", "unstarted", "#64748b"),
    ("In Progress", "started", "#f59e0b"),
    ("In Review", "started", "#8b5cf6"),
    ("Done", "completed", "#22c55e"),
    ("Canceled", "canceled", "#ef4444"),
]


@dataclass(frozen=True, slots=True)
class RequestContext:
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    role: str


async def ensure_seed_data(session: AsyncSession) -> None:
    settings = get_settings()
    workspace = await session.scalar(select(Workspace).limit(1))
    if workspace is None:
        workspace = Workspace(
            name=settings.default_workspace_name,
            slug=settings.default_workspace_slug,
        )
        session.add(workspace)
        await session.flush()

    if settings.auth_mode == "development":
        user = await session.scalar(select(User).limit(1))
        if user is None:
            user = User(
                email=settings.default_user_email,
                display_name=settings.default_user_name,
            )
            session.add(user)
            await session.flush()

        membership = await session.scalar(
            select(Membership).where(
                Membership.workspace_id == workspace.id,
                Membership.user_id == user.id,
            )
        )
        if membership is None:
            session.add(Membership(workspace_id=workspace.id,
                        user_id=user.id, role="owner"))
    else:
        await bootstrap_owner_from_environment(session)

    existing_states = {
        state.name
        for state in await session.scalars(
            select(WorkflowState).where(
                WorkflowState.workspace_id == workspace.id)
        )
    }
    for position, (name, category, color) in enumerate(DEFAULT_STATES):
        if name not in existing_states:
            session.add(
                WorkflowState(
                    workspace_id=workspace.id,
                    name=name,
                    category=category,
                    color=color,
                    position=position,
                )
            )

    specs = load_agent_specs(settings.agent_definitions_dir)
    for spec in specs:
        definition = await session.scalar(
            select(AgentDefinition).where(
                AgentDefinition.workspace_id == workspace.id,
                AgentDefinition.slug == spec.slug,
                AgentDefinition.revision == spec.revision,
            )
        )
        values = {
            "name": spec.name,
            "description": spec.description,
            "system_prompt": spec.system_prompt,
            "allowed_tools": spec.allowed_tools,
            "skills": spec.skills,
            "max_iterations": spec.max_iterations,
            "approval_policy": spec.approval_policy,
            "is_active": spec.is_active,
        }
        if definition is None:
            session.add(
                AgentDefinition(
                    workspace_id=workspace.id,
                    slug=spec.slug,
                    revision=spec.revision,
                    model_profile=spec.model_profile,
                    **values,
                )
            )
        else:
            # Model assignment is managed in the application UI and must
            # survive restarts/reseeds of the YAML role definitions.
            for key, value in values.items():
                setattr(definition, key, value)
    await session.commit()


async def get_request_context(session: AsyncSession) -> RequestContext:
    """Resolve the seeded development identity when AUTH_MODE=development."""
    row = await session.execute(
        select(Workspace.id, User.id, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .join(User, User.id == Membership.user_id)
        .order_by(Membership.created_at)
        .limit(1)
    )
    result = row.first()
    if result is None:
        raise RuntimeError("Seed data is missing")
    return RequestContext(workspace_id=result[0], user_id=result[1], role=result[2])
