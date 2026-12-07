from __future__ import annotations

import base64
import hashlib
import json
import math
import posixpath
import shlex
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.experiments.connectors import (
    HFJobsConnector,
    hf_jobs_connector_for,
    wandb_connector_for,
)
from control_center.experiments.spec import (
    ExperimentSpec,
    ExperimentSuiteSpec,
    parse_experiment_spec,
)
from control_center.models import (
    Artifact,
    ExternalJob,
    ExternalResource,
    IntegrationConnection,
    Issue,
    ProjectResourceLink,
    ToolInvocation,
)
from control_center.services.crypto import encrypt_secret
from control_center.services.git_providers import get_git_connector
from control_center.services.resources import get_linked_repository

TERMINAL_JOB_STATES = {"COMPLETED", "ERROR", "CANCELED", "DELETED"}


def _json_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _redact_secrets(text: str, values: list[Any]) -> str:
    """Remove known credential values before persisting provider errors."""
    redacted = text
    candidates = sorted(
        {str(value) for value in values if value is not None and str(value)},
        key=len,
        reverse=True,
    )
    for value in candidates:
        redacted = redacted.replace(value, "[REDACTED]")
    return redacted


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def create_hf_connection(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    name: str,
    token: str,
    namespace: str = "",
) -> IntegrationConnection:
    connection = IntegrationConnection(
        workspace_id=workspace_id,
        provider="huggingface",
        name=name,
        status="active",
        config={"namespace": namespace},
        secret_ciphertext=encrypt_secret(json.dumps({"token": token})),
    )
    session.add(connection)
    return connection


def create_wandb_connection(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    name: str,
    api_key: str,
    entity: str = "",
    base_url: str = "",
) -> IntegrationConnection:
    connection = IntegrationConnection(
        workspace_id=workspace_id,
        provider="wandb",
        name=name,
        status="active",
        config={"entity": entity, "base_url": base_url},
        secret_ciphertext=encrypt_secret(json.dumps({"api_key": api_key})),
    )
    session.add(connection)
    return connection


async def get_hf_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID | None = None,
) -> IntegrationConnection:
    query = select(IntegrationConnection).where(
        IntegrationConnection.workspace_id == workspace_id,
        IntegrationConnection.provider == "huggingface",
        IntegrationConnection.status == "active",
    )
    if connection_id is not None:
        query = query.where(IntegrationConnection.id == connection_id)
    connection = await session.scalar(query.order_by(IntegrationConnection.created_at).limit(1))
    if connection is None:
        raise ValueError("No active Hugging Face Jobs connection is configured")
    return connection


async def get_wandb_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID | None = None,
) -> IntegrationConnection | None:
    query = select(IntegrationConnection).where(
        IntegrationConnection.workspace_id == workspace_id,
        IntegrationConnection.provider == "wandb",
        IntegrationConnection.status == "active",
    )
    if connection_id is not None:
        query = query.where(IntegrationConnection.id == connection_id)
    return await session.scalar(query.order_by(IntegrationConnection.created_at).limit(1))


async def create_experiment_spec_artifact(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    issue_id: uuid.UUID,
    spec: ExperimentSpec,
    run_id: uuid.UUID | None = None,
    name: str | None = None,
) -> Artifact:
    artifact = Artifact(
        workspace_id=workspace_id,
        run_id=run_id,
        issue_id=issue_id,
        kind="experiment_spec",
        name=name or f"Experiment: {spec.name}",
        content=spec.canonical_json(),
        approval_status="draft",
        artifact_metadata={"spec_hash": spec.spec_hash(), "source_type": spec.source.type},
    )
    session.add(artifact)
    await session.flush()
    return artifact


async def resolve_experiment_repository(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None,
    repository_id: uuid.UUID | None,
) -> tuple[ExternalResource, IntegrationConnection]:
    if repository_id is None:
        if project_id is None:
            raise ValueError("A project-linked repository is required")
        linked = await get_linked_repository(session, project_id)
        if linked is None:
            raise ValueError("No active repository is linked to this project")
        return linked
    query = (
        select(ExternalResource, IntegrationConnection)
        .join(
            IntegrationConnection,
            IntegrationConnection.id == ExternalResource.connection_id,
        )
        .join(
            ProjectResourceLink,
            ProjectResourceLink.resource_id == ExternalResource.id,
        )
        .where(
            ExternalResource.id == repository_id,
            ExternalResource.workspace_id == workspace_id,
            IntegrationConnection.status == "active",
        )
    )
    if project_id is not None:
        query = query.where(ProjectResourceLink.project_id == project_id)
    row = await session.execute(query.limit(1))
    result = row.first()
    if result is None:
        raise ValueError("Repository is not linked to this project")
    return result[0], result[1]


async def _github_json(
    connection: IntegrationConnection,
    method: str,
    path: str,
    **kwargs,
) -> Any:
    return await get_git_connector(connection.provider).request(connection, method, path, **kwargs)


async def resolve_experiment_spec_provenance(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    issue_id: uuid.UUID | None,
    spec: ExperimentSpec,
    hf_connection_id: uuid.UUID | None = None,
) -> ExperimentSpec:
    """Resolve mutable source/volume references before an approval is granted."""
    project_id = None
    if issue_id is not None:
        project_id = await session.scalar(select(Issue.project_id).where(Issue.id == issue_id))
    if spec.source.type == "github":
        resource, connection = await resolve_experiment_repository(
            session,
            workspace_id=workspace_id,
            project_id=project_id,
            repository_id=spec.source.repository_id,
        )
        payload = await _github_json(
            connection,
            "GET",
            f"/repos/{resource.name}/commits/{spec.source.ref}",
        )
        commit_sha = str(payload.get("sha") or "")
        if not commit_sha:
            raise ValueError("Unable to resolve the experiment script revision")
        spec.source.resolved_commit_sha = commit_sha

    repository_volumes = [
        volume for volume in spec.volumes if volume.type in {"model", "dataset", "space"}
    ]
    if repository_volumes:
        hf_connection = await get_hf_connection(session, workspace_id, hf_connection_id)
        connector = hf_jobs_connector_for(hf_connection)
        for volume in repository_volumes:
            resolved = await connector.resolve_repo_revision(
                volume.type,
                volume.source,
                volume.resolved_revision or volume.revision or "main",
            )
            if not resolved:
                raise ValueError(f"Unable to resolve {volume.type} revision for {volume.source}")
            volume.resolved_revision = resolved
    return spec


async def create_experiment_suite_artifact(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    issue_id: uuid.UUID,
    spec: ExperimentSuiteSpec,
    name: str | None = None,
) -> Artifact:
    artifact = Artifact(
        workspace_id=workspace_id,
        issue_id=issue_id,
        kind="experiment_suite",
        name=name or f"Experiment suite: {spec.name}",
        content=spec.canonical_json(),
        approval_status="draft",
        artifact_metadata={
            "spec_hash": spec.spec_hash(),
            "case_count": len(spec.cases),
            "comparison_metric": spec.comparison.metric_key,
        },
    )
    session.add(artifact)
    await session.flush()
    return artifact


async def commit_inline_script(
    session: AsyncSession,
    *,
    artifact: Artifact,
    spec: ExperimentSpec,
    project_id: uuid.UUID | None,
) -> dict[str, str]:
    resource, connection = await resolve_experiment_repository(
        session,
        workspace_id=artifact.workspace_id,
        project_id=project_id,
        repository_id=spec.source.repository_id,
    )
    source = spec.source
    branch = source.branch or f"agent/experiments/{artifact.id.hex[:10]}"
    script_hash = _json_hash(
        {
            "repository_id": str(resource.id),
            "path": source.script_path,
            "script": source.script,
            "base_branch": source.base_branch,
        }
    )
    existing = artifact.artifact_metadata.get("script_commit") or {}
    if existing.get("script_hash") == script_hash:
        return existing

    repo = resource.name
    base_branch = source.base_branch or str(
        resource.resource_metadata.get("default_branch") or "main"
    )
    try:
        base_ref = await _github_json(
            connection, "GET", f"/repos/{repo}/git/ref/heads/{base_branch}"
        )
        base_sha = base_ref["object"]["sha"]
    except Exception as exc:
        raise ValueError(f"Unable to resolve base branch {base_branch}: {exc}") from exc

    try:
        await _github_json(
            connection,
            "POST",
            f"/repos/{repo}/git/refs",
            json={"ref": f"refs/heads/{branch}", "sha": base_sha},
        )
    except Exception as exc:
        if "422" not in str(exc) and "Reference already exists" not in str(exc):
            raise

    file_path = source.script_path
    if source.working_directory:
        file_path = f"{source.working_directory.rstrip('/')}/{file_path}"
    encoded = base64.b64encode((source.script or "").encode()).decode()
    existing_file = None
    try:
        existing_file = await _github_json(
            connection,
            "GET",
            f"/repos/{repo}/contents/{file_path}",
            params={"ref": branch},
        )
    except Exception:
        existing_file = None
    commit_sha = ""
    if existing_file is not None:
        current = str(existing_file.get("content") or "").replace("\n", "")
        if current == encoded:
            branch_ref = await _github_json(
                connection, "GET", f"/repos/{repo}/git/ref/heads/{branch}"
            )
            commit_sha = str((branch_ref.get("object") or {}).get("sha") or "")
    if not commit_sha:
        payload = {
            "message": f"Add experiment script for {spec.name}",
            "content": encoded,
            "branch": branch,
        }
        if existing_file is not None and existing_file.get("sha"):
            payload["sha"] = existing_file["sha"]
        committed = await _github_json(
            connection,
            "PUT",
            f"/repos/{repo}/contents/{file_path}",
            json=payload,
        )
        commit_sha = str((committed.get("commit") or {}).get("sha") or "")

    pr_url = ""
    if source.open_pull_request:
        owner = repo.split("/", 1)[0]
        existing_prs = await _github_json(
            connection,
            "GET",
            f"/repos/{repo}/pulls",
            params={"state": "open", "head": f"{owner}:{branch}", "base": base_branch},
        )
        if existing_prs:
            pr_url = str(existing_prs[0].get("html_url") or "")
        else:
            pr = await _github_json(
                connection,
                "POST",
                f"/repos/{repo}/pulls",
                json={
                    "title": f"Experiment script: {spec.name}",
                    "head": branch,
                    "base": base_branch,
                    "body": "Agent-authored experiment script committed by Control Center.",
                    "draft": True,
                },
            )
            pr_url = str(pr.get("html_url") or "")

    result = {
        "script_hash": script_hash,
        "repository": repo,
        "branch": branch,
        "path": file_path,
        "commit_sha": commit_sha,
        "pr_url": pr_url,
        "connection_id": str(connection.id),
    }
    artifact.artifact_metadata = {**artifact.artifact_metadata, "script_commit": result}
    await session.flush()
    return result


async def _estimate_cost(
    connector: HFJobsConnector,
    *,
    flavor: str,
    timeout_seconds: int,
    budget: float,
    hardware: list[dict[str, Any]] | None = None,
) -> float:
    hardware = hardware if hardware is not None else await connector.list_hardware()
    entry = next((item for item in hardware if item.get("name") == flavor), None)
    if entry is None:
        if budget > 0:
            raise ValueError(f"Hardware flavor {flavor} is not available for cost validation")
        return 0.0
    unit_cost = float(entry.get("unit_cost_usd") or 0)
    unit_label = str(entry.get("unit_label") or "minute").lower()
    if unit_label.startswith("minute"):
        estimate = unit_cost * math.ceil(timeout_seconds / 60)
    elif unit_label.startswith("hour"):
        estimate = unit_cost * math.ceil(timeout_seconds / 3600)
    elif unit_label.startswith("second"):
        estimate = unit_cost * timeout_seconds
    else:
        estimate = 0.0
    if budget > 0 and estimate > budget:
        raise ValueError(
            f"Estimated job cost ${estimate:.4f} exceeds approved budget ${budget:.4f}"
        )
    return round(estimate, 6)


def _job_command(
    *,
    spec: ExperimentSpec,
    repository: str,
    private: bool,
    commit_sha: str,
) -> list[str]:
    source = spec.source
    command = source.command or ["python", source.script_path]
    command_text = shlex.join(command)
    if source.type == "inline" and not source.commit:
        encoded = base64.b64encode((source.script or "").encode()).decode()
        target = source.script_path
        if source.working_directory:
            target = f"{source.working_directory.rstrip('/')}/{target}"
        writer = (
            "import base64; from pathlib import Path; "
            f"Path({('/workspace/' + target)!r}).write_bytes("
            f"base64.b64decode({encoded!r}))"
        )
        workdir = (
            f"/workspace/{source.working_directory}" if source.working_directory else "/workspace"
        )
        target_dir = posixpath.dirname(target)
        script = (
            "set -e; "
            f"mkdir -p {shlex.quote('/workspace/' + target_dir)} && "
            f"python -c {shlex.quote(writer)} && "
            f"cd {shlex.quote(workdir)} && {command_text}"
        )
        return ["bash", "-lc", script]

    if private:
        # Keep the variable expansion outside shell quotes so the job secret is
        # resolved at runtime without placing the token in the command itself.
        clone_target = f'"https://x-access-token:${{GITHUB_TOKEN}}@github.com/{repository}.git"'
    else:
        clone_target = shlex.quote(f"https://github.com/{repository}.git")
    workdir = f"/workspace/{source.working_directory}" if source.working_directory else "/workspace"
    script = (
        "set -e; "
        "if ! command -v git >/dev/null 2>&1; then "
        "apt-get update -qq && apt-get install -y -qq git >/dev/null; fi; "
        f"git clone {clone_target} /workspace && "
        f"cd /workspace && git checkout {shlex.quote(commit_sha)} && "
        f"cd {shlex.quote(workdir)} && {command_text}"
    )
    return ["bash", "-lc", script]


def _volume_payloads(spec: ExperimentSpec, job_id: uuid.UUID) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for volume in spec.volumes:
        item: dict[str, Any] = {
            "type": volume.type,
            "source": volume.source,
            "mount_path": volume.mount_path,
            "read_only": volume.read_only,
        }
        if volume.mode == "output":
            item["read_only"] = False
            item["path"] = _output_volume_prefix(volume, job_id)
        else:
            revision = volume.resolved_revision or volume.revision
            if volume.type in {"model", "dataset", "space"} and revision:
                item["revision"] = revision
            if volume.path:
                item["path"] = volume.path
        payloads.append(item)
    return payloads


def _output_volume_prefix(volume, job_id: uuid.UUID) -> str:
    base = volume.path.strip("/")
    suffix = f"control-center-runs/{job_id.hex}"
    return f"{base}/{suffix}" if base else suffix


def _output_volumes(spec: ExperimentSpec, job_id: uuid.UUID) -> list[dict[str, Any]]:
    return [
        {
            "source": volume.source,
            "path": _output_volume_prefix(volume, job_id),
            "mount_path": volume.mount_path,
        }
        for volume in spec.volumes
        if volume.mode == "output" and volume.type == "bucket"
    ]


def _job_stage(payload: dict[str, Any]) -> str:
    stage = payload.get("stage")
    if stage:
        return str(stage)
    status = payload.get("status") or {}
    if isinstance(status, dict):
        return str(status.get("stage") or "")
    return str(status or "")


def _result_summary(job: ExternalJob, wandb_summary: dict[str, Any] | None) -> str:
    lines = [
        f"# Experiment result: {job.name}",
        "",
        f"Status: **{job.status}**",
        f"Hardware: `{job.hardware_flavor}`",
        f"HF Job: `{job.external_id}`",
    ]
    if job.wandb_run_url:
        lines.append(f"W&B run: {job.wandb_run_url}")
    if job.script_repository:
        lines.append(
            f"Script: `{job.script_repository}/{job.script_path}` at `{job.script_commit_sha}`"
        )
    try:
        spec = parse_experiment_spec(job.spec_snapshot)
    except Exception:
        spec = None
    if spec is not None and spec.volumes:
        lines.extend(["", "## Input and output volumes"])
        for volume in spec.volumes:
            revision = volume.resolved_revision or volume.revision or "unversioned"
            lines.append(
                f"- `{volume.mode}` {volume.type} `{volume.source}` "
                f"at `{revision}` mounted at `{volume.mount_path}`"
            )
    if job.output_artifacts:
        lines.extend(["", "## Output files"])
        for output in job.output_artifacts:
            files = output.get("files") if isinstance(output, dict) else None
            if not isinstance(files, list):
                continue
            for item in files[:50]:
                if isinstance(item, dict):
                    lines.append(
                        f"- `{item.get('path', '')}` ({item.get('size', 'unknown')} bytes)"
                    )
    if job.metrics:
        lines.extend(
            [
                "",
                "## Observed resource metrics",
                "```json",
                json.dumps(job.metrics, indent=2)[:8000],
                "```",
            ]
        )
    if wandb_summary:
        lines.extend(
            [
                "",
                "## Observed W&B summary",
                "```json",
                json.dumps(wandb_summary, indent=2)[:12000],
                "```",
            ]
        )
    if job.logs_tail:
        lines.extend(["", "## Log tail", "```text", job.logs_tail[-12000:], "```"])
    return "\n".join(lines)


async def submit_experiment_job(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    artifact_id: uuid.UUID,
    hf_connection_id: uuid.UUID | None = None,
    wandb_connection_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    retry_nonce: str | None = None,
) -> ExternalJob:
    # Serialize submissions for the same approved artifact. The unique
    # idempotency key remains the final guard, but the row lock prevents two
    # concurrent HTTP requests from both calling the provider first.
    artifact = await session.scalar(
        select(Artifact)
        .where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if artifact is None:
        raise ValueError("Experiment specification not found")
    if artifact.kind != "experiment_spec":
        raise ValueError("Artifact is not an experiment specification")
    if artifact.approval_status != "approved":
        raise ValueError("Experiment specification must be approved before submission")
    return await submit_experiment_spec_job(
        session,
        workspace_id=workspace_id,
        spec=parse_experiment_spec(artifact.content),
        artifact=artifact,
        hf_connection_id=hf_connection_id,
        wandb_connection_id=wandb_connection_id,
        run_id=run_id,
        retry_nonce=retry_nonce,
    )


async def submit_experiment_spec_job(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    spec: ExperimentSpec,
    artifact: Artifact | None = None,
    suite_artifact: Artifact | None = None,
    suite_case_key: str = "",
    suite_spec_hash: str = "",
    suite_spec_snapshot: dict[str, Any] | None = None,
    case_parameters: dict[str, Any] | None = None,
    hf_connection_id: uuid.UUID | None = None,
    wandb_connection_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    retry_nonce: str | None = None,
    precomputed_estimate: float | None = None,
) -> ExternalJob:
    if (artifact is None) == (suite_artifact is None):
        raise ValueError("Exactly one experiment definition must be supplied")
    if artifact is not None:
        if artifact.kind != "experiment_spec":
            raise ValueError("Artifact is not an experiment specification")
        if artifact.approval_status != "approved":
            raise ValueError("Experiment specification must be approved before submission")
    if suite_artifact is not None:
        if suite_artifact.kind != "experiment_suite":
            raise ValueError("Artifact is not an experiment suite")
        if suite_artifact.approval_status != "approved":
            raise ValueError("Experiment suite must be approved before submission")
        if not suite_case_key:
            raise ValueError("A suite case key is required")

    anchor = artifact or suite_artifact
    assert anchor is not None
    spec_hash = spec.spec_hash()
    idempotency_material = (
        f"{anchor.id}:{spec_hash}:{retry_nonce or ''}"
        if artifact is not None
        else (
            f"{anchor.id}:suite:{suite_spec_hash}:{suite_case_key}:{spec_hash}:{retry_nonce or ''}"
        )
    )
    idempotency_key = hashlib.sha256(idempotency_material.encode()).hexdigest()
    existing = await session.scalar(
        select(ExternalJob).where(
            ExternalJob.workspace_id == workspace_id,
            ExternalJob.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return existing

    hf_connection = await get_hf_connection(session, workspace_id, hf_connection_id)
    hf_connector = hf_jobs_connector_for(hf_connection)
    if not getattr(hf_connector, "token", ""):
        raise ValueError("Hugging Face Jobs connection has no API token")
    wandb_connection = None
    if spec.tracking.enabled:
        wandb_connection = await get_wandb_connection(session, workspace_id, wandb_connection_id)
        if wandb_connection is None:
            raise ValueError("W&B tracking is enabled but no W&B connection is configured")
        if not _secret_payload(wandb_connection).get("api_key"):
            raise ValueError("W&B connection has no API key")

    project_id = None
    if anchor.issue_id is not None:
        project_id = await session.scalar(
            select(Issue.project_id).where(Issue.id == anchor.issue_id)
        )
    resource = None
    git_connection = None
    commit_info: dict[str, str] = {}
    if spec.source.type == "github" or spec.source.commit:
        resource, git_connection = await resolve_experiment_repository(
            session,
            workspace_id=workspace_id,
            project_id=project_id,
            repository_id=spec.source.repository_id,
        )
    if spec.source.type == "inline" and spec.source.commit:
        commit_info = await commit_inline_script(
            session,
            artifact=anchor,
            spec=spec,
            project_id=project_id,
        )
        commit_sha = commit_info["commit_sha"]
    elif spec.source.type == "github" and resource is not None and git_connection is not None:
        commit_sha = spec.source.resolved_commit_sha or ""
        if not commit_sha:
            payload = await _github_json(
                git_connection,
                "GET",
                f"/repos/{resource.name}/commits/{spec.source.ref}",
            )
            commit_sha = str(payload.get("sha") or spec.source.ref)
        commit_info = {
            "repository": resource.name,
            "branch": spec.source.ref,
            "path": spec.source.script_path,
            "commit_sha": commit_sha,
            "pr_url": "",
            "connection_id": str(git_connection.id),
        }
    else:
        commit_sha = ""

    estimate = (
        precomputed_estimate
        if precomputed_estimate is not None
        else await _estimate_cost(
            hf_connector,
            flavor=spec.runtime.flavor,
            timeout_seconds=spec.runtime.timeout_seconds,
            budget=spec.budget.max_cost_usd,
        )
    )

    job = ExternalJob(
        workspace_id=workspace_id,
        project_id=project_id,
        issue_id=anchor.issue_id,
        run_id=run_id or anchor.run_id,
        artifact_id=artifact.id if artifact is not None else None,
        connection_id=hf_connection.id,
        wandb_connection_id=wandb_connection.id if wandb_connection else None,
        suite_artifact_id=suite_artifact.id if suite_artifact is not None else None,
        suite_case_key=suite_case_key,
        suite_spec_hash=suite_spec_hash,
        suite_spec_snapshot=suite_spec_snapshot or {},
        case_parameters=case_parameters or {},
        provider="huggingface",
        namespace=str(hf_connection.config.get("namespace") or ""),
        name=spec.name,
        status="SUBMITTING",
        idempotency_key=idempotency_key,
        spec_hash=spec_hash,
        spec_snapshot=spec.model_dump(mode="json"),
        hardware_flavor=spec.runtime.flavor,
        timeout_seconds=spec.runtime.timeout_seconds,
        estimated_cost_usd=estimate,
        cost_source="hardware_estimate",
        script_repository=commit_info.get("repository", ""),
        script_branch=commit_info.get("branch", ""),
        script_path=commit_info.get("path", spec.source.script_path),
        script_commit_sha=commit_info.get("commit_sha", ""),
        script_pr_url=commit_info.get("pr_url", ""),
        submitted_at=datetime.now(UTC),
    )
    session.add(job)
    await session.flush()

    private = bool(resource.resource_metadata.get("private")) if resource else False
    secrets: dict[str, str] = {}
    if resource is not None and private and git_connection is not None:
        secrets["GITHUB_TOKEN"] = await get_git_connector(git_connection.provider).get_access_token(
            git_connection
        )
    if spec.runtime.needs_hf_token:
        secrets["HF_TOKEN"] = hf_connector.token
        secrets["HUGGING_FACE_HUB_TOKEN"] = hf_connector.token
    env = dict(spec.runtime.env)
    env["CONTROL_CENTER_EXPERIMENT_ID"] = str(job.id)
    if spec.tracking.enabled and wandb_connection is not None:
        entity = spec.tracking.entity or str(wandb_connection.config.get("entity") or "")
        project = spec.tracking.project or "experiments"
        run_name = spec.tracking.run_name or spec.name
        job.wandb_entity = entity
        job.wandb_project = project
        job.wandb_run_id = job.id.hex
        base_url = str(wandb_connection.config.get("base_url") or "https://wandb.ai")
        job.wandb_run_url = (
            f"{base_url.rstrip('/')}/{entity}/{project}/runs/{job.wandb_run_id}"
            if entity
            else f"{base_url.rstrip('/')}/{project}/runs/{job.wandb_run_id}"
        )
        env.update(
            {
                "WANDB_ENTITY": entity,
                "WANDB_PROJECT": project,
                "WANDB_RUN_ID": job.wandb_run_id,
                "WANDB_NAME": run_name,
                "WANDB_RUN_GROUP": spec.tracking.group,
                "WANDB_TAGS": ",".join(spec.tracking.tags),
            }
        )
        wandb_payload = _secret_payload(wandb_connection)
        secrets["WANDB_API_KEY"] = str(wandb_payload.get("api_key") or "")

    command = _job_command(
        spec=spec,
        repository=resource.name if resource else "",
        private=private,
        commit_sha=commit_sha,
    )
    volumes = _volume_payloads(spec, job.id)
    payload = {
        "image": spec.runtime.image,
        "command": command,
        "env": env,
        "secrets": secrets,
        "flavor": spec.runtime.flavor,
        "timeout": spec.runtime.timeout_seconds,
        "name": f"cc-{job.id.hex[:12]}",
        "labels": {
            "control_center_job_id": str(job.id),
            "workspace_id": str(workspace_id),
        },
    }
    if volumes:
        payload["volumes"] = volumes
    if suite_artifact is not None:
        payload["labels"]["suite_artifact_id"] = str(suite_artifact.id)
        payload["labels"]["suite_case_key"] = suite_case_key
    try:
        submitted = await hf_connector.submit_job(payload)
        job.external_id = str(submitted.get("id") or "")
        job.provider_url = str(submitted.get("url") or "")
        job.status = _job_stage(submitted) or "SCHEDULING"
        job.submitted_at = datetime.now(UTC)
        job.last_synced_at = datetime.now(UTC)
        if job.run_id is not None:
            session.add(
                ToolInvocation(
                    workspace_id=workspace_id,
                    run_id=job.run_id,
                    tool_name="huggingface.submit_job",
                    arguments={
                        "experiment_spec_id": str(artifact.id) if artifact else None,
                        "suite_artifact_id": (str(suite_artifact.id) if suite_artifact else None),
                        "suite_case_key": suite_case_key or None,
                        "hardware": spec.runtime.flavor,
                        "timeout_seconds": spec.runtime.timeout_seconds,
                        "script_repository": job.script_repository,
                        "script_commit_sha": job.script_commit_sha,
                        "secret_names": sorted(secrets),
                    },
                    status="succeeded",
                    result={
                        "job_id": job.external_id,
                        "url": submitted.get("url"),
                        "status": job.status,
                    },
                    external_ref=str(submitted.get("url") or ""),
                    completed_at=datetime.now(UTC),
                )
            )
    except Exception as exc:
        sensitive_values = [
            *secrets.values(),
            getattr(hf_connector, "token", ""),
            _secret_payload(wandb_connection).get("api_key") if wandb_connection else "",
        ]
        safe_error = _redact_secrets(str(exc), sensitive_values)
        job.status = "ERROR"
        job.error = safe_error[:4000]
        job.completed_at = datetime.now(UTC)
        if job.run_id is not None:
            session.add(
                ToolInvocation(
                    workspace_id=workspace_id,
                    run_id=job.run_id,
                    tool_name="huggingface.submit_job",
                    arguments={
                        "experiment_spec_id": str(artifact.id) if artifact else None,
                        "suite_artifact_id": (str(suite_artifact.id) if suite_artifact else None),
                        "suite_case_key": suite_case_key or None,
                        "hardware": spec.runtime.flavor,
                        "secret_names": sorted(secrets),
                    },
                    status="failed",
                    error=safe_error[:2000],
                    completed_at=datetime.now(UTC),
                )
            )
    await session.flush()
    return job


async def sync_external_job(
    session: AsyncSession,
    job: ExternalJob,
) -> ExternalJob:
    hf_connection = await session.get(IntegrationConnection, job.connection_id)
    if hf_connection is None:
        raise ValueError("Hugging Face connection no longer exists")
    connector = hf_jobs_connector_for(hf_connection)
    payload = await connector.get_job(job.external_id)
    stage = _job_stage(payload)
    if stage:
        job.status = stage
    if payload.get("url"):
        job.provider_url = str(payload["url"])
    job.started_at = _parse_datetime(payload.get("started_at")) or job.started_at
    job.completed_at = _parse_datetime(payload.get("finished_at")) or job.completed_at
    try:
        job.logs_tail = (await connector.get_logs(job.external_id, tail=200))[-20000:]
    except Exception:
        pass
    try:
        job.metrics = await connector.get_metrics(job.external_id)
    except Exception:
        pass
    wandb_summary = None
    if job.wandb_connection_id and job.wandb_run_id:
        wandb_connection = await session.get(IntegrationConnection, job.wandb_connection_id)
        if wandb_connection is not None:
            try:
                wandb_summary = await wandb_connector_for(wandb_connection).get_run_summary(
                    entity=job.wandb_entity,
                    project=job.wandb_project,
                    run_id=job.wandb_run_id,
                )
                if wandb_summary.get("url"):
                    job.wandb_run_url = str(wandb_summary["url"])
                job.metrics = {**job.metrics, "wandb": wandb_summary.get("summary", {})}
            except Exception:
                pass
    if job.status in TERMINAL_JOB_STATES:
        job.completed_at = job.completed_at or datetime.now(UTC)
        # Keep the provider-billed amount unknown until a billing connector can
        # provide it. The hardware estimate must not masquerade as actual spend.
        try:
            spec = parse_experiment_spec(job.spec_snapshot)
            output_artifacts: list[dict[str, Any]] = []
            list_bucket_files = getattr(connector, "list_bucket_files", None)
            if list_bucket_files is not None:
                for output in _output_volumes(spec, job.id):
                    try:
                        files = await list_bucket_files(
                            output["source"],
                            prefix=output["path"],
                            limit=200,
                        )
                    except Exception:
                        files = []
                    if files:
                        output_artifacts.append({**output, "files": files[:200]})
            job.output_artifacts = output_artifacts
        except Exception:
            job.output_artifacts = job.output_artifacts or []
        job.result_summary = _result_summary(job, wandb_summary)
        existing = await session.scalar(
            select(Artifact).where(
                Artifact.workspace_id == job.workspace_id,
                Artifact.external_job_id == job.id,
                Artifact.kind == "experiment_result",
            )
        )
        metadata = {
            "external_job_id": str(job.id),
            "provider_job_id": job.external_id,
            "provider_job_url": job.provider_url,
            "status": job.status,
            "wandb_run_url": job.wandb_run_url,
            "suite_artifact_id": (str(job.suite_artifact_id) if job.suite_artifact_id else None),
            "suite_case_key": job.suite_case_key or None,
            "script_commit_sha": job.script_commit_sha,
            "estimated_cost_usd": job.estimated_cost_usd,
            "actual_cost_usd": job.actual_cost_usd,
            "cost_source": job.cost_source,
            "output_artifacts": job.output_artifacts,
        }
        if existing is None:
            session.add(
                Artifact(
                    workspace_id=job.workspace_id,
                    run_id=job.run_id,
                    issue_id=job.issue_id,
                    external_job_id=job.id,
                    kind="experiment_result",
                    name=f"Experiment result: {job.name}",
                    uri=job.wandb_run_url or job.provider_url,
                    content=job.result_summary,
                    approval_status="approved",
                    artifact_metadata=metadata,
                )
            )
        else:
            existing.uri = job.wandb_run_url or job.provider_url
            existing.content = job.result_summary
            existing.artifact_metadata = {
                **existing.artifact_metadata,
                **metadata,
            }
    job.last_synced_at = datetime.now(UTC)
    await session.flush()
    return job


async def retry_external_job(
    session: AsyncSession,
    job: ExternalJob,
) -> ExternalJob:
    # Lock the original attempt so concurrent retry clicks cannot both submit
    # a replacement provider job.
    await session.refresh(job, with_for_update=True)
    if job.status not in TERMINAL_JOB_STATES:
        raise ValueError("Only terminal jobs can be retried")
    spec = parse_experiment_spec(job.spec_snapshot)
    if job.artifact_id is not None:
        artifact = await session.get(Artifact, job.artifact_id)
        if artifact is None:
            raise ValueError("The original experiment specification is no longer available")
        if artifact.approval_status != "approved":
            raise ValueError("The original experiment specification is no longer approved")
        current_spec = parse_experiment_spec(artifact.content)
        if current_spec.spec_hash() != job.spec_hash:
            raise ValueError("The experiment specification changed after this job ran")
        return await submit_experiment_spec_job(
            session,
            workspace_id=job.workspace_id,
            spec=spec,
            artifact=artifact,
            hf_connection_id=job.connection_id,
            wandb_connection_id=job.wandb_connection_id,
            run_id=job.run_id,
            retry_nonce=str(job.id),
        )
    if job.suite_artifact_id is not None:
        suite_artifact = await session.get(Artifact, job.suite_artifact_id)
        if suite_artifact is None:
            raise ValueError("The original experiment suite is no longer available")
        if suite_artifact.approval_status != "approved":
            raise ValueError("The original experiment suite is no longer approved")
        historical_suite = (
            ExperimentSuiteSpec.model_validate(job.suite_spec_snapshot)
            if job.suite_spec_snapshot
            else ExperimentSuiteSpec.model_validate_json(suite_artifact.content)
        )
        if job.suite_spec_hash and historical_suite.spec_hash() != job.suite_spec_hash:
            raise ValueError("The stored suite snapshot no longer matches its hash")
        case = next(
            (item for item in historical_suite.cases if item.key == job.suite_case_key),
            None,
        )
        if case is None:
            raise ValueError("The original suite case no longer exists")
        if historical_suite.spec_for_case(case).spec_hash() != job.spec_hash:
            raise ValueError("The experiment suite changed after this job ran")
        return await submit_experiment_spec_job(
            session,
            workspace_id=job.workspace_id,
            spec=spec,
            suite_artifact=suite_artifact,
            suite_case_key=job.suite_case_key,
            suite_spec_hash=job.suite_spec_hash,
            suite_spec_snapshot=historical_suite.model_dump(mode="json"),
            case_parameters=job.case_parameters,
            hf_connection_id=job.connection_id,
            wandb_connection_id=job.wandb_connection_id,
            run_id=job.run_id,
            retry_nonce=str(job.id),
        )
    raise ValueError("The original experiment definition is no longer available")


async def cancel_external_job(
    session: AsyncSession,
    job: ExternalJob,
) -> ExternalJob:
    hf_connection = await session.get(IntegrationConnection, job.connection_id)
    if hf_connection is None:
        raise ValueError("Hugging Face connection no longer exists")
    if job.external_id and job.status not in TERMINAL_JOB_STATES:
        await hf_jobs_connector_for(hf_connection).cancel_job(job.external_id)
        job.status = "CANCELED"
        job.completed_at = datetime.now(UTC)
        await session.flush()
    return job


def _secret_payload(connection: IntegrationConnection) -> dict[str, Any]:
    from control_center.services.crypto import decrypt_secret

    if not connection.secret_ciphertext:
        return {}
    value = json.loads(decrypt_secret(connection.secret_ciphertext))
    return value if isinstance(value, dict) else {}
