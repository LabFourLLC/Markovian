from __future__ import annotations

import json
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import select
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from control_center.config import get_settings
from control_center.db import SessionLocal
from control_center.models import (
    ExternalResource,
    IntegrationConnection,
    ProjectResourceLink,
    Proposal,
    ToolInvocation,
)
from control_center.services.capabilities import (
    RunCapability,
    ToolPolicyError,
    authorize_tool,
    resolve_capability,
)
from control_center.services.changesets import validate_operations
from control_center.services.context import build_project_context
from control_center.services.git_providers import get_git_connector
from control_center.services.work import get_project

mcp = MCPServer(
    "control-center",
    instructions=(
        "Scoped project-control-center tools. Permissions are enforced by the "
        "gateway independently of the model."
    ),
)
_current_capability: ContextVar[RunCapability | None] = ContextVar(
    "current_capability", default=None
)


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


async def _invoke(tool_name: str, arguments: dict[str, Any], handler) -> Any:
    capability = _current_capability.get()
    if capability is None:
        raise ToolPolicyError("Missing run capability")

    async with SessionLocal() as session:
        invocation = ToolInvocation(
            workspace_id=capability.workspace_id,
            run_id=capability.run_id,
            tool_name=tool_name,
            arguments=_json_safe(arguments),
            status="running",
        )
        session.add(invocation)
        await session.commit()
        try:
            authorize_tool(capability, tool_name)
            result = await handler(session, capability)
            invocation.status = "succeeded"
            invocation.result = _json_safe(result)
            invocation.completed_at = datetime.now(UTC)
            await session.commit()
            return result
        except ToolPolicyError as exc:
            invocation.status = "denied"
            invocation.error = str(exc)[:2000]
            invocation.completed_at = datetime.now(UTC)
            await session.commit()
            raise
        except Exception as exc:
            invocation.status = "failed"
            invocation.error = str(exc)[:2000]
            invocation.completed_at = datetime.now(UTC)
            await session.commit()
            raise


@mcp.custom_route("/health", methods=["GET"])
async def health(_request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "tool-gateway"})


@mcp.tool(
    name="project_get_context",
    description="Read the scoped project, milestones, deliverables, and issues.",
)
async def project_get_context(project_id: str | None = None) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        selected_project = project_id or (
            str(capability.project_id) if capability.project_id else None
        )
        if selected_project is None:
            raise ValueError("This run is not attached to a project")
        project = await get_project(
            session,
            capability.workspace_id,
            uuid.UUID(selected_project),
        )
        return await build_project_context(session, project.id)

    return await _invoke(
        "project.get_context",
        {"project_id": project_id},
        handler,
    )


@mcp.tool(
    name="project_propose_changeset",
    description=(
        "Create a reviewable project changeset. This never applies changes directly."),
)
async def project_propose_changeset(
    summary: str,
    operations: list[dict[str, Any]],
) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        if capability.project_id is None:
            raise ValueError("This run is not attached to a project")
        validated = validate_operations(operations)
        existing = await session.scalar(
            select(Proposal).where(Proposal.run_id == capability.run_id)
        )
        if existing is not None:
            return {
                "proposal_id": str(existing.id),
                "status": existing.status,
                "operation_count": len(existing.operations),
            }
        proposal = Proposal(
            workspace_id=capability.workspace_id,
            run_id=capability.run_id,
            project_id=capability.project_id,
            summary=summary[:4000],
            operations=[operation.model_dump(mode="json")
                        for operation in validated],
        )
        session.add(proposal)
        await session.flush()
        return {
            "proposal_id": str(proposal.id),
            "status": proposal.status,
            "operation_count": len(validated),
        }

    return await _invoke(
        "project.propose_changeset",
        {"summary": summary, "operations": operations},
        handler,
    )


async def _linked_repository(
    session,
    capability: RunCapability,
) -> tuple[ExternalResource, IntegrationConnection]:
    if capability.project_id is None:
        raise ValueError("This run is not attached to a project")
    row = await session.execute(
        select(ExternalResource, IntegrationConnection)
        .join(
            ProjectResourceLink,
            ProjectResourceLink.resource_id == ExternalResource.id,
        )
        .join(
            IntegrationConnection,
            IntegrationConnection.id == ExternalResource.connection_id,
        )
        .where(
            ProjectResourceLink.project_id == capability.project_id,
            ExternalResource.resource_type == "repository",
            IntegrationConnection.status == "active",
        )
        .limit(1)
    )
    result = row.first()
    if result is None:
        raise ValueError("No active repository is linked to this project")
    return result[0], result[1]


@mcp.tool(
    name="github_read_repository",
    description=(
        "Read repository metadata, a file, or a directory from the linked GitHub repository."
    ),
)
async def github_read_repository(
    path: str = "",
    ref: str | None = None,
) -> Any:
    async def handler(session, capability: RunCapability) -> Any:
        resource, connection = await _linked_repository(session, capability)
        connector = get_git_connector(connection.provider)
        if path:
            return await connector.request(
                connection,
                "GET",
                f"/repos/{resource.name}/contents/{path}",
                params={"ref": ref} if ref else None,
            )
        return await connector.request(connection, "GET", f"/repos/{resource.name}")

    return await _invoke(
        "github.read_repository",
        {"path": path, "ref": ref},
        handler,
    )


@mcp.tool(
    name="github_create_branch",
    description="Create an agent-owned branch in the linked repository.",
)
async def github_create_branch(branch: str, base: str | None = None) -> Any:
    async def handler(session, capability: RunCapability) -> Any:
        resource, connection = await _linked_repository(session, capability)
        connector = get_git_connector(connection.provider)
        base_branch = base
        if base_branch is None:
            repository = await connector.request(connection, "GET", f"/repos/{resource.name}")
            base_branch = repository["default_branch"]
        ref = await connector.request(
            connection,
            "GET",
            f"/repos/{resource.name}/git/ref/heads/{base_branch}",
        )
        return await connector.request(
            connection,
            "POST",
            f"/repos/{resource.name}/git/refs",
            json={
                "ref": f"refs/heads/{branch}",
                "sha": ref["object"]["sha"],
            },
        )

    return await _invoke(
        "github.create_branch",
        {"branch": branch, "base": base},
        handler,
    )


@mcp.tool(
    name="github_open_pull_request",
    description="Open a draft pull request in the linked repository.",
)
async def github_open_pull_request(
    title: str,
    head: str,
    base: str,
    body: str = "",
    draft: bool = True,
) -> Any:
    async def handler(session, capability: RunCapability) -> Any:
        resource, connection = await _linked_repository(session, capability)
        connector = get_git_connector(connection.provider)
        return await connector.request(
            connection,
            "POST",
            f"/repos/{resource.name}/pulls",
            json={
                "title": title,
                "head": head,
                "base": base,
                "body": body,
                "draft": draft,
            },
        )

    return await _invoke(
        "github.open_pull_request",
        {"title": title, "head": head, "base": base, "draft": draft},
        handler,
    )


@mcp.tool(
    name="github_get_checks",
    description="Read check runs for a commit or branch ref in the linked repository.",
)
async def github_get_checks(ref: str) -> Any:
    async def handler(session, capability: RunCapability) -> Any:
        resource, connection = await _linked_repository(session, capability)
        connector = get_git_connector(connection.provider)
        return await connector.request(
            connection,
            "GET",
            f"/repos/{resource.name}/commits/{ref}/check-runs",
        )

    return await _invoke("github.get_checks", {"ref": ref}, handler)


class CapabilityMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope.get("path") == "/health":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        authorization = headers.get("authorization", "")
        token = authorization.removeprefix("Bearer ").strip()
        capability = None
        if token:
            async with SessionLocal() as session:
                capability = await resolve_capability(session, token)
        if capability is None:
            response = JSONResponse(
                {"error": "invalid_or_expired_run_capability"}, status_code=401)
            await response(scope, receive, send)
            return

        context_token = _current_capability.set(capability)
        try:
            await self.app(scope, receive, send)
        finally:
            _current_capability.reset(context_token)


settings = get_settings()
app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=settings.tool_gateway_allowed_hosts,
    ),
)
app = CapabilityMiddleware(app)
