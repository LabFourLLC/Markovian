from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.agents.registry import TOOL_REGISTRY
from control_center.config import get_settings
from control_center.models import AgentDefinition, AgentRun
from control_center.services.auth import token_digest


class ToolPolicyError(PermissionError):
    pass


@dataclass(frozen=True, slots=True)
class RunCapability:
    run_id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    issue_id: uuid.UUID | None
    agent_slug: str
    mode: str
    allowed_tools: frozenset[str]
    tool_scope: dict[str, Any]
    expires_at: datetime


async def issue_run_capability(
    session: AsyncSession,
    run: AgentRun,
    definition: AgentDefinition,
) -> str:
    settings = get_settings()
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(
        UTC) + timedelta(seconds=settings.agent_run_timeout_seconds + 300)
    run.capability_token_hash = token_digest(raw_token)
    run.capability_expires_at = expires_at
    run.tool_scope = {
        **run.tool_scope,
        "agent_slug": definition.slug,
        "agent_revision": definition.revision,
        "allowed_tools": list(definition.allowed_tools),
        "approval_policy": definition.approval_policy,
    }
    await session.flush()
    return raw_token


async def resolve_capability(
    session: AsyncSession,
    raw_token: str,
) -> RunCapability | None:
    run = await session.scalar(
        select(AgentRun).where(
            AgentRun.capability_token_hash == token_digest(raw_token))
    )
    if run is None or run.capability_expires_at is None:
        return None
    expires_at = run.capability_expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        return None
    if run.status not in {"preparing", "running"}:
        return None
    scope = dict(run.tool_scope or {})
    return RunCapability(
        run_id=run.id,
        workspace_id=run.workspace_id,
        project_id=run.project_id,
        issue_id=run.issue_id,
        agent_slug=str(scope.get("agent_slug", "")),
        mode=run.mode,
        allowed_tools=frozenset(scope.get("allowed_tools", [])),
        tool_scope=scope,
        expires_at=expires_at,
    )


def authorize_tool(capability: RunCapability, tool_name: str) -> None:
    spec = TOOL_REGISTRY.get(tool_name)
    if spec is None:
        raise ToolPolicyError(f"Unknown tool: {tool_name}")
    if tool_name not in capability.allowed_tools:
        raise ToolPolicyError(
            f"Tool is not granted to this agent: {tool_name}")

    policy = dict(capability.tool_scope.get("approval_policy", {}))
    decision = policy.get(tool_name, "auto")
    if decision == "deny":
        raise ToolPolicyError(f"Tool is denied by policy: {tool_name}")
    if capability.mode == "plan" and not (
        spec.access == "read" or tool_name == "project.propose_changeset"
    ):
        raise ToolPolicyError(
            f"Tool is not available during planning: {tool_name}")
    if decision == "human":
        approved = set(capability.tool_scope.get("approved_tools", []))
        if tool_name not in approved:
            raise ToolPolicyError(
                f"Tool requires an approved execution plan: {tool_name}")


async def revoke_run_capability(session: AsyncSession, run: AgentRun) -> None:
    run.capability_token_hash = None
    run.capability_expires_at = None
    await session.flush()
