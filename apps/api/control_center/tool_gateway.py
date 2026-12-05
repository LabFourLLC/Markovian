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
from control_center.experiments.connectors import (
    hf_jobs_connector_for,
    wandb_connector_for,
)
from control_center.experiments.service import (
    create_experiment_spec_artifact,
    get_hf_connection,
    get_wandb_connection,
    submit_experiment_job,
    sync_external_job,
)
from control_center.experiments.spec import parse_experiment_spec
from control_center.models import (
    Artifact,
    ExternalJob,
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
    description=("Create a reviewable project changeset. This never applies changes directly."),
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
            operations=[operation.model_dump(mode="json") for operation in validated],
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


@mcp.tool(
    name="experiment_propose_spec",
    description=(
        "Create a reviewable experiment specification. Inline source.script content can be "
        "committed to a GitHub branch after approval; submission always requires approval."
    ),
)
async def experiment_propose_spec(
    spec: dict[str, Any],
    name: str = "",
) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        if capability.issue_id is None:
            raise ValueError("Experiment specifications must be attached to an issue")
        parsed = parse_experiment_spec(spec)
        artifact = await create_experiment_spec_artifact(
            session,
            workspace_id=capability.workspace_id,
            issue_id=capability.issue_id,
            spec=parsed,
            run_id=capability.run_id,
            name=name or f"Experiment: {parsed.name}",
        )
        return {
            "artifact_id": str(artifact.id),
            "name": artifact.name,
            "spec_hash": parsed.spec_hash(),
            "approval_status": artifact.approval_status,
        }

    return await _invoke(
        "experiment.propose_spec",
        {"name": name, "spec": spec},
        handler,
    )


@mcp.tool(
    name="artifact_write",
    description="Write a non-secret artifact such as a job script or analysis note.",
)
async def artifact_write(
    kind: str,
    name: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        if kind not in {"job_script", "experiment_result", "analysis", "note"}:
            raise ValueError("Unsupported artifact kind")
        artifact = Artifact(
            workspace_id=capability.workspace_id,
            run_id=capability.run_id,
            issue_id=capability.issue_id,
            kind=kind,
            name=name[:300],
            content=content[:200_000],
            approval_status="approved",
            artifact_metadata=metadata or {},
        )
        session.add(artifact)
        await session.flush()
        return {"artifact_id": str(artifact.id), "kind": kind, "name": artifact.name}

    return await _invoke(
        "artifact.write",
        {"kind": kind, "name": name, "metadata": metadata or {}},
        handler,
    )


@mcp.tool(
    name="huggingface_inspect_resource",
    description="List available Hugging Face Jobs hardware flavors.",
)
async def huggingface_inspect_resource() -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        connection = await get_hf_connection(session, capability.workspace_id)
        hardware = await hf_jobs_connector_for(connection).list_hardware()
        return {"namespace": connection.config.get("namespace"), "hardware": hardware}

    return await _invoke("huggingface.inspect_resource", {}, handler)


@mcp.tool(
    name="huggingface_get_job",
    description="Read a Hugging Face Job submitted by this workspace.",
)
async def huggingface_get_job(job_id: str) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        job = await session.scalar(
            select(ExternalJob).where(
                ExternalJob.id == uuid.UUID(job_id),
                ExternalJob.workspace_id == capability.workspace_id,
            )
        )
        if job is None:
            raise ValueError("External job not found")
        job = await sync_external_job(session, job)
        return {
            "id": str(job.id),
            "external_id": job.external_id,
            "status": job.status,
            "url": job.wandb_run_url,
            "metrics": job.metrics,
            "error": job.error,
        }

    return await _invoke("huggingface.get_job", {"job_id": job_id}, handler)


@mcp.tool(
    name="huggingface_submit_job",
    description="Submit an approved experiment specification to Hugging Face Jobs.",
)
async def huggingface_submit_job(artifact_id: str) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        job = await submit_experiment_job(
            session,
            workspace_id=capability.workspace_id,
            artifact_id=uuid.UUID(artifact_id),
            run_id=capability.run_id,
        )
        return {
            "job_id": str(job.id),
            "external_id": job.external_id,
            "status": job.status,
        }

    return await _invoke(
        "huggingface.submit_job",
        {"artifact_id": artifact_id},
        handler,
    )


@mcp.tool(
    name="wandb_query_runs",
    description="Query W&B runs for a project.",
)
async def wandb_query_runs(
    entity: str = "",
    project: str = "",
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        connection = await get_wandb_connection(session, capability.workspace_id)
        if connection is None:
            raise ValueError("No W&B connection is configured")
        runs = await wandb_connector_for(connection).query_runs(
            entity=entity or str(connection.config.get("entity") or ""),
            project=project,
            filters=filters,
        )
        return {"runs": runs}

    return await _invoke(
        "wandb.query_runs",
        {"entity": entity, "project": project, "filters": filters or {}},
        handler,
    )


@mcp.tool(
    name="wandb_get_run_summary",
    description="Read one W&B run summary.",
)
async def wandb_get_run_summary(
    entity: str,
    project: str,
    run_id: str,
) -> dict[str, Any]:
    async def handler(session, capability: RunCapability) -> dict[str, Any]:
        connection = await get_wandb_connection(session, capability.workspace_id)
        if connection is None:
            raise ValueError("No W&B connection is configured")
        return await wandb_connector_for(connection).get_run_summary(
            entity=entity or str(connection.config.get("entity") or ""),
            project=project,
            run_id=run_id,
        )

    return await _invoke(
        "wandb.get_run_summary",
        {"entity": entity, "project": project, "run_id": run_id},
        handler,
    )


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
            response = JSONResponse({"error": "invalid_or_expired_run_capability"}, status_code=401)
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
