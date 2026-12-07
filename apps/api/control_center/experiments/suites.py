from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from control_center.experiments.connectors import hf_jobs_connector_for
from control_center.experiments.service import (
    TERMINAL_JOB_STATES,
    _estimate_cost,
    _secret_payload,
    get_hf_connection,
    get_wandb_connection,
    resolve_experiment_spec_provenance,
    retry_external_job,
    submit_experiment_spec_job,
)
from control_center.experiments.spec import (
    ExperimentSuiteSpec,
    parse_experiment_spec,
    parse_experiment_suite,
)
from control_center.models import (
    ActivityEvent,
    Artifact,
    Deliverable,
    ExternalJob,
    Issue,
    Project,
)


def _approval_for_hash(artifact: Artifact, spec_hash: str) -> dict[str, Any] | None:
    history = artifact.artifact_metadata.get("approval_history")
    if not isinstance(history, list):
        return None
    for event in reversed(history):
        if not isinstance(event, dict):
            continue
        if event.get("decision") != "approved":
            continue
        if spec_hash and event.get("spec_hash") not in {None, spec_hash}:
            continue
        return event
    return None


async def resolve_suite_provenance(
    session: AsyncSession,
    *,
    artifact: Artifact,
    hf_connection_id: uuid.UUID | None = None,
) -> ExperimentSuiteSpec:
    suite = parse_experiment_suite(artifact.content)
    suite.experiment = await resolve_experiment_spec_provenance(
        session,
        workspace_id=artifact.workspace_id,
        issue_id=artifact.issue_id,
        spec=suite.experiment,
        hf_connection_id=hf_connection_id,
    )
    artifact.content = suite.canonical_json()
    artifact.artifact_metadata = {
        **artifact.artifact_metadata,
        "spec_hash": suite.spec_hash(),
        "case_count": len(suite.cases),
        "comparison_metric": suite.comparison.metric_key,
    }
    return suite


async def submit_experiment_suite(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    suite_artifact_id: uuid.UUID,
    hf_connection_id: uuid.UUID | None = None,
    wandb_connection_id: uuid.UUID | None = None,
    retry_failed: bool = False,
) -> list[ExternalJob]:
    # Hold the suite row for the submission transaction. Concurrent submit
    # requests then observe the jobs created by the first request instead of
    # both calling HF for the same case.
    suite_artifact = await session.scalar(
        select(Artifact)
        .where(
            Artifact.id == suite_artifact_id,
            Artifact.workspace_id == workspace_id,
            Artifact.kind == "experiment_suite",
        )
        .with_for_update()
    )
    if suite_artifact is None:
        raise ValueError("Experiment suite not found")
    if suite_artifact.approval_status != "approved":
        raise ValueError("Experiment suite must be approved before submission")
    suite = parse_experiment_suite(suite_artifact.content)
    suite_hash = suite.spec_hash()
    suite_snapshot = suite.model_dump(mode="json")

    hf_connection = await get_hf_connection(session, workspace_id, hf_connection_id)
    hf_connector = hf_jobs_connector_for(hf_connection)
    if not getattr(hf_connector, "token", ""):
        raise ValueError("Hugging Face Jobs connection has no API token")
    wandb_connection = None
    if suite.experiment.tracking.enabled:
        wandb_connection = await get_wandb_connection(session, workspace_id, wandb_connection_id)
        if wandb_connection is None:
            raise ValueError("W&B tracking is enabled but no W&B connection is configured")
        if not _secret_payload(wandb_connection).get("api_key"):
            raise ValueError("W&B connection has no API key")

    hardware = await hf_connector.list_hardware()
    estimates: dict[str, float] = {}
    for case in suite.cases:
        spec = suite.spec_for_case(case)
        estimates[case.key] = await _estimate_cost(
            hf_connector,
            flavor=spec.runtime.flavor,
            timeout_seconds=spec.runtime.timeout_seconds,
            budget=spec.budget.max_cost_usd,
            hardware=hardware,
        )
    total_estimate = round(sum(estimates.values()), 6)

    existing = list(
        (
            await session.scalars(
                select(ExternalJob)
                .where(
                    ExternalJob.workspace_id == workspace_id,
                    ExternalJob.suite_artifact_id == suite_artifact.id,
                    ExternalJob.suite_spec_hash == suite_hash,
                )
                .order_by(ExternalJob.created_at)
            )
        ).all()
    )
    jobs_by_case: dict[str, ExternalJob] = {}
    for job in existing:
        # Existing rows are ascending; keep the most recent attempt per case.
        jobs_by_case[job.suite_case_key] = job

    # Approved aggregate budget covers all attempts, including retries. Missing
    # cases and explicitly retried failures are the only new planned spend.
    existing_cost = sum(job.estimated_cost_usd for job in existing)
    new_case_cost = sum(estimates[case.key] for case in suite.cases if case.key not in jobs_by_case)
    retry_cost = (
        sum(
            estimates[case.key]
            for case in suite.cases
            if case.key in jobs_by_case
            and jobs_by_case[case.key].status in TERMINAL_JOB_STATES
            and jobs_by_case[case.key].status != "COMPLETED"
        )
        if retry_failed
        else 0.0
    )
    planned_cost = round(existing_cost + new_case_cost + retry_cost, 6)
    if suite.budget.max_total_cost_usd > 0 and (
        planned_cost > suite.budget.max_total_cost_usd
        or (not existing and total_estimate > suite.budget.max_total_cost_usd)
    ):
        raise ValueError(
            f"Estimated suite cost ${planned_cost:.4f} exceeds approved budget "
            f"${suite.budget.max_total_cost_usd:.4f}"
        )

    result: list[ExternalJob] = []
    for case in suite.cases:
        current = jobs_by_case.get(case.key)
        if current is not None:
            if (
                retry_failed
                and current.status in TERMINAL_JOB_STATES
                and current.status != "COMPLETED"
            ):
                current = await retry_external_job(session, current)
            result.append(current)
            continue
        spec = suite.spec_for_case(case)
        job = await submit_experiment_spec_job(
            session,
            workspace_id=workspace_id,
            spec=spec,
            suite_artifact=suite_artifact,
            suite_case_key=case.key,
            suite_spec_hash=suite_hash,
            suite_spec_snapshot=suite_snapshot,
            case_parameters=dict(case.parameters),
            hf_connection_id=hf_connection.id,
            wandb_connection_id=wandb_connection.id if wandb_connection else None,
            precomputed_estimate=estimates[case.key],
        )
        result.append(job)
    await session.flush()
    return result


def _numeric_metric(metrics: dict[str, Any], metric_key: str) -> float | None:
    if not metric_key:
        return None
    candidates: list[Any] = [metrics.get(metric_key)]
    wandb_metrics = metrics.get("wandb")
    if isinstance(wandb_metrics, dict):
        candidates.append(wandb_metrics.get(metric_key))
        if metric_key.startswith("wandb."):
            candidates.append(wandb_metrics.get(metric_key.removeprefix("wandb.")))
    for source in list(candidates):
        if isinstance(source, dict):
            current: Any = source
            for part in metric_key.split("."):
                if not isinstance(current, dict):
                    current = None
                    break
                current = current.get(part)
            candidates.append(current)
    for value in candidates:
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, int | float) and math.isfinite(float(value)):
            return float(value)
        if isinstance(value, str):
            try:
                parsed = float(value)
            except ValueError:
                continue
            if math.isfinite(parsed):
                return parsed
    return None


def _duration_seconds(job: ExternalJob) -> float | None:
    if job.started_at is None or job.completed_at is None:
        return None
    return max(0.0, (job.completed_at - job.started_at).total_seconds())


async def compare_experiment_suite(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    suite_artifact_id: uuid.UUID,
    metric_key: str = "",
) -> dict[str, Any]:
    suite_artifact = await session.scalar(
        select(Artifact).where(
            Artifact.id == suite_artifact_id,
            Artifact.workspace_id == workspace_id,
            Artifact.kind == "experiment_suite",
        )
    )
    if suite_artifact is None:
        raise ValueError("Experiment suite not found")
    suite = parse_experiment_suite(suite_artifact.content)
    suite_hash = suite.spec_hash()
    selected_metric = metric_key or suite.comparison.metric_key
    jobs = list(
        (
            await session.scalars(
                select(ExternalJob)
                .where(
                    ExternalJob.workspace_id == workspace_id,
                    ExternalJob.suite_artifact_id == suite_artifact.id,
                    ExternalJob.suite_spec_hash == suite_hash,
                )
                .order_by(ExternalJob.created_at)
            )
        ).all()
    )
    job_ids = [job.id for job in jobs]
    promotions: list[Artifact] = []
    if job_ids:
        promotions = list(
            (
                await session.scalars(
                    select(Artifact).where(
                        Artifact.workspace_id == workspace_id,
                        Artifact.kind == "promoted_experiment_result",
                        Artifact.external_job_id.in_(job_ids),
                    )
                )
            ).all()
        )
    promotion_by_job: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for artifact in promotions:
        if artifact.external_job_id is None:
            continue
        promotion_by_job.setdefault(artifact.external_job_id, []).append(
            {
                "artifact_id": str(artifact.id),
                "deliverable_id": (
                    str(artifact.deliverable_id) if artifact.deliverable_id else None
                ),
                "name": artifact.name,
            }
        )

    rows: list[dict[str, Any]] = []
    best_job_id: uuid.UUID | None = None
    best_value: float | None = None
    for job in jobs:
        metric_value = _numeric_metric(job.metrics, selected_metric)
        row = {
            "job_id": str(job.id),
            "case_key": job.suite_case_key,
            "name": job.name,
            "status": job.status,
            "parameters": job.case_parameters,
            "metric_key": selected_metric,
            "metric_value": metric_value,
            "hardware_flavor": job.hardware_flavor,
            "duration_seconds": _duration_seconds(job),
            "estimated_cost_usd": job.estimated_cost_usd,
            "actual_cost_usd": job.actual_cost_usd,
            "cost_source": job.cost_source,
            "external_id": job.external_id,
            "provider_url": job.provider_url,
            "wandb_run_url": job.wandb_run_url,
            "script_repository": job.script_repository,
            "script_commit_sha": job.script_commit_sha,
            "error": job.error,
            "result_summary": job.result_summary,
            "promotions": promotion_by_job.get(job.id, []),
        }
        rows.append(row)
        if job.status == "COMPLETED" and metric_value is not None:
            if (
                best_value is None
                or (suite.comparison.direction == "maximize" and metric_value > best_value)
                or (suite.comparison.direction == "minimize" and metric_value < best_value)
            ):
                best_job_id = job.id
                best_value = metric_value

    completed = sum(1 for job in jobs if job.status == "COMPLETED")
    failed = sum(1 for job in jobs if job.status in {"ERROR", "CANCELED", "DELETED"})
    running = sum(1 for job in jobs if job.status not in TERMINAL_JOB_STATES)
    return {
        "suite": {
            "id": str(suite_artifact.id),
            "name": suite.name,
            "approval_status": suite_artifact.approval_status,
            "spec_hash": suite_hash,
            "case_count": len(suite.cases),
            "max_total_cost_usd": suite.budget.max_total_cost_usd,
            "max_jobs": suite.budget.max_jobs,
            "approval": _approval_for_hash(suite_artifact, suite_hash),
        },
        "metric_key": selected_metric,
        "direction": suite.comparison.direction,
        "jobs": rows,
        "best_job_id": str(best_job_id) if best_job_id else None,
        "totals": {
            "jobs": len(jobs),
            "completed": completed,
            "failed": failed,
            "running": running,
            "estimated_cost_usd": round(
                sum(job.estimated_cost_usd for job in jobs),
                6,
            ),
            "actual_cost_usd": (
                round(sum(job.actual_cost_usd or 0.0 for job in jobs), 6)
                if any(job.actual_cost_usd is not None for job in jobs)
                else None
            ),
        },
    }


async def promote_experiment_result(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    suite_artifact_id: uuid.UUID,
    job_id: uuid.UUID,
    deliverable_id: uuid.UUID,
    note: str = "",
) -> Artifact:
    suite_artifact = await session.scalar(
        select(Artifact).where(
            Artifact.id == suite_artifact_id,
            Artifact.workspace_id == workspace_id,
            Artifact.kind == "experiment_suite",
        )
    )
    if suite_artifact is None:
        raise ValueError("Experiment suite not found")
    if suite_artifact.approval_status != "approved":
        raise ValueError("Experiment suite must be approved before promotion")
    job = await session.scalar(
        select(ExternalJob).where(
            ExternalJob.id == job_id,
            ExternalJob.workspace_id == workspace_id,
            ExternalJob.suite_artifact_id == suite_artifact.id,
        )
    )
    if job is None:
        raise ValueError("Experiment job does not belong to this suite")
    if job.status != "COMPLETED":
        raise ValueError("Only completed experiment jobs can be promoted")

    deliverable_row = await session.execute(
        select(Deliverable, Project)
        .join(Project, Project.id == Deliverable.project_id)
        .where(
            Deliverable.id == deliverable_id,
            Project.workspace_id == workspace_id,
        )
    )
    deliverable_result = deliverable_row.first()
    if deliverable_result is None:
        raise ValueError("Deliverable not found")
    deliverable, project = deliverable_result
    issue_project_id = None
    if suite_artifact.issue_id is not None:
        issue_project_id = await session.scalar(
            select(Issue.project_id).where(Issue.id == suite_artifact.issue_id)
        )
    if issue_project_id is not None and issue_project_id != project.id:
        raise ValueError("Deliverable must belong to the experiment's project")

    existing = await session.scalar(
        select(Artifact).where(
            Artifact.workspace_id == workspace_id,
            Artifact.kind == "promoted_experiment_result",
            Artifact.external_job_id == job.id,
            Artifact.deliverable_id == deliverable.id,
        )
    )
    if existing is not None:
        return existing

    suite = parse_experiment_suite(suite_artifact.content)
    # Promotion provenance must describe the configuration that actually
    # produced this result, not a later revision of the suite.
    spec = parse_experiment_spec(job.spec_snapshot)
    now = datetime.now(UTC)
    metadata = {
        "suite_artifact_id": str(suite_artifact.id),
        "suite_name": suite.name,
        "suite_case_key": job.suite_case_key,
        "case_parameters": job.case_parameters,
        "external_job_id": str(job.id),
        "provider_job_id": job.external_id,
        "provider_job_url": job.provider_url,
        "wandb_run_url": job.wandb_run_url,
        "script_repository": job.script_repository,
        "script_commit_sha": job.script_commit_sha,
        "script_path": job.script_path,
        "spec_hash": job.spec_hash,
        "suite_spec_hash": job.suite_spec_hash,
        "approval": _approval_for_hash(suite_artifact, job.suite_spec_hash),
        "volumes": [volume.model_dump(mode="json") for volume in spec.volumes],
        "metrics": job.metrics,
        "estimated_cost_usd": job.estimated_cost_usd,
        "actual_cost_usd": job.actual_cost_usd,
        "cost_source": job.cost_source,
        "promotion_note": note,
    }
    artifact = Artifact(
        workspace_id=workspace_id,
        run_id=job.run_id,
        issue_id=job.issue_id,
        deliverable_id=deliverable.id,
        external_job_id=job.id,
        kind="promoted_experiment_result",
        name=f"Promoted result: {job.name}",
        uri=job.wandb_run_url or job.provider_url,
        content=job.result_summary,
        approval_status="approved",
        approved_by=actor_user_id,
        approved_at=now,
        artifact_metadata=metadata,
    )
    session.add(artifact)
    session.add(
        ActivityEvent(
            workspace_id=workspace_id,
            project_id=project.id,
            issue_id=job.issue_id,
            actor_type="user",
            actor_id=str(actor_user_id),
            event_type="experiment.result_promoted",
            payload={
                "artifact_id": str(artifact.id),
                "external_job_id": str(job.id),
                "suite_artifact_id": str(suite_artifact.id),
                "suite_case_key": job.suite_case_key,
                "deliverable_id": str(deliverable.id),
                "metric": suite.comparison.metric_key,
                "estimated_cost_usd": job.estimated_cost_usd,
                "actual_cost_usd": job.actual_cost_usd,
            },
        )
    )
    await session.flush()
    return artifact
