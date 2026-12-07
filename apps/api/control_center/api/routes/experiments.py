from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from control_center.api.deps import ContextDep, SessionDep, require_roles
from control_center.experiments.connectors import (
    hf_jobs_connector_for,
    wandb_connector_for,
)
from control_center.experiments.service import (
    cancel_external_job,
    create_experiment_spec_artifact,
    create_experiment_suite_artifact,
    create_hf_connection,
    create_wandb_connection,
    retry_external_job,
    submit_experiment_job,
    sync_external_job,
)
from control_center.experiments.spec import (
    parse_experiment_spec,
    parse_experiment_suite,
)
from control_center.experiments.suites import (
    compare_experiment_suite,
    promote_experiment_result,
    submit_experiment_suite,
)
from control_center.models import Artifact, ExternalJob, IntegrationConnection
from control_center.schemas import (
    ArtifactRead,
    ExperimentResultPromotionCreate,
    ExperimentSpecCreate,
    ExperimentSuiteCreate,
    ExperimentSuiteSubmit,
    ExternalJobRead,
    ExternalJobSubmit,
    HuggingFaceConnectionCreate,
    IntegrationConnectionRead,
    IntegrationConnectionTestRead,
    WandbConnectionCreate,
)
from control_center.services.work import get_issue

router = APIRouter(tags=["experiments"])


async def _connection(session, workspace_id: uuid.UUID, connection_id: uuid.UUID):
    connection = await session.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.workspace_id == workspace_id,
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Connection not found")
    return connection


async def _job(session, workspace_id: uuid.UUID, job_id: uuid.UUID) -> ExternalJob:
    job = await session.scalar(
        select(ExternalJob).where(
            ExternalJob.id == job_id,
            ExternalJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise HTTPException(status_code=404, detail="External job not found")
    return job


@router.post(
    "/integrations/huggingface",
    response_model=IntegrationConnectionRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("owner", "admin"))],
)
async def create_huggingface_connection(
    payload: HuggingFaceConnectionCreate,
    session: SessionDep,
    context: ContextDep,
) -> IntegrationConnection:
    connection = create_hf_connection(
        session,
        workspace_id=context.workspace_id,
        name=payload.name,
        token=payload.token,
        namespace=payload.namespace,
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Connection name already exists") from exc
    await session.refresh(connection)
    return connection


@router.post(
    "/integrations/wandb",
    response_model=IntegrationConnectionRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("owner", "admin"))],
)
async def create_wandb_connection_route(
    payload: WandbConnectionCreate,
    session: SessionDep,
    context: ContextDep,
) -> IntegrationConnection:
    connection = create_wandb_connection(
        session,
        workspace_id=context.workspace_id,
        name=payload.name,
        api_key=payload.api_key,
        entity=payload.entity,
        base_url=payload.base_url,
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Connection name already exists") from exc
    await session.refresh(connection)
    return connection


@router.post(
    "/integrations/{connection_id}/test",
    response_model=IntegrationConnectionTestRead,
)
async def test_connection(
    connection_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> IntegrationConnectionTestRead:
    connection = await _connection(session, context.workspace_id, connection_id)
    try:
        if connection.provider == "huggingface":
            result = await hf_jobs_connector_for(connection).validate()
        elif connection.provider == "wandb":
            result = await wandb_connector_for(connection).validate()
        else:
            raise ValueError(f"{connection.provider} does not support connection tests")
        return IntegrationConnectionTestRead(ok=True, name=str(result.get("name") or ""))
    except Exception as exc:
        return IntegrationConnectionTestRead(ok=False, error=str(exc)[:1000])


@router.get("/integrations/{connection_id}/hf-hardware")
async def hf_hardware(
    connection_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[dict]:
    connection = await _connection(session, context.workspace_id, connection_id)
    if connection.provider != "huggingface":
        raise HTTPException(status_code=409, detail="Connection is not Hugging Face")
    return await hf_jobs_connector_for(connection).list_hardware()


@router.get("/integrations/{connection_id}/wandb/runs")
async def wandb_runs(
    connection_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
    entity: str = "",
    project: str = "",
    limit: int = 20,
) -> list[dict]:
    connection = await _connection(session, context.workspace_id, connection_id)
    if connection.provider != "wandb":
        raise HTTPException(status_code=409, detail="Connection is not W&B")
    return await wandb_connector_for(connection).query_runs(
        entity=entity or str(connection.config.get("entity") or ""),
        project=project,
        limit=limit,
    )


@router.post(
    "/experiment-specs",
    response_model=ArtifactRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_experiment_spec(
    payload: ExperimentSpecCreate,
    session: SessionDep,
    context: ContextDep,
) -> Artifact:
    await get_issue(session, context.workspace_id, payload.issue_id)
    try:
        spec = parse_experiment_spec(payload.spec)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid experiment spec: {exc}") from exc
    artifact = await create_experiment_spec_artifact(
        session,
        workspace_id=context.workspace_id,
        issue_id=payload.issue_id,
        spec=spec,
        name=payload.name,
    )
    await session.commit()
    await session.refresh(artifact)
    return artifact


@router.post(
    "/experiment-suites",
    response_model=ArtifactRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_experiment_suite(
    payload: ExperimentSuiteCreate,
    session: SessionDep,
    context: ContextDep,
) -> Artifact:
    await get_issue(session, context.workspace_id, payload.issue_id)
    try:
        spec = parse_experiment_suite(payload.spec)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid experiment suite: {exc}") from exc
    artifact = await create_experiment_suite_artifact(
        session,
        workspace_id=context.workspace_id,
        issue_id=payload.issue_id,
        spec=spec,
        name=payload.name,
    )
    await session.commit()
    await session.refresh(artifact)
    return artifact


@router.get("/experiment-suites", response_model=list[ArtifactRead])
async def list_experiment_suites(
    session: SessionDep,
    context: ContextDep,
    issue_id: uuid.UUID | None = None,
) -> list[Artifact]:
    query = select(Artifact).where(
        Artifact.workspace_id == context.workspace_id,
        Artifact.kind == "experiment_suite",
    )
    if issue_id is not None:
        query = query.where(Artifact.issue_id == issue_id)
    result = await session.scalars(query.order_by(Artifact.created_at.desc()).limit(100))
    return list(result.all())


@router.get("/experiment-suites/{artifact_id}", response_model=ArtifactRead)
async def read_experiment_suite(
    artifact_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> Artifact:
    artifact = await session.scalar(
        select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == context.workspace_id,
            Artifact.kind == "experiment_suite",
        )
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Experiment suite not found")
    return artifact


@router.post(
    "/experiment-suites/{artifact_id}/submit",
    response_model=list[ExternalJobRead],
    status_code=status.HTTP_201_CREATED,
)
async def submit_experiment_suite_route(
    artifact_id: uuid.UUID,
    payload: ExperimentSuiteSubmit,
    session: SessionDep,
    context: ContextDep,
) -> list[ExternalJob]:
    suite = await session.scalar(
        select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == context.workspace_id,
            Artifact.kind == "experiment_suite",
        )
    )
    if suite is None:
        raise HTTPException(status_code=404, detail="Experiment suite not found")
    try:
        jobs = await submit_experiment_suite(
            session,
            workspace_id=context.workspace_id,
            suite_artifact_id=artifact_id,
            hf_connection_id=payload.hf_connection_id,
            wandb_connection_id=payload.wandb_connection_id,
            retry_failed=payload.retry_failed,
        )
        await session.commit()
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return jobs


@router.get("/experiment-suites/{artifact_id}/comparison")
async def compare_experiment_suite_route(
    artifact_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
    metric_key: str = "",
) -> dict:
    try:
        return await compare_experiment_suite(
            session,
            workspace_id=context.workspace_id,
            suite_artifact_id=artifact_id,
            metric_key=metric_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/experiment-suites/{artifact_id}/promote",
    response_model=ArtifactRead,
    status_code=status.HTTP_201_CREATED,
)
async def promote_experiment_result_route(
    artifact_id: uuid.UUID,
    payload: ExperimentResultPromotionCreate,
    session: SessionDep,
    context: ContextDep,
) -> Artifact:
    suite = await session.scalar(
        select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == context.workspace_id,
            Artifact.kind == "experiment_suite",
        )
    )
    if suite is None:
        raise HTTPException(status_code=404, detail="Experiment suite not found")
    try:
        artifact = await promote_experiment_result(
            session,
            workspace_id=context.workspace_id,
            actor_user_id=context.user_id,
            suite_artifact_id=artifact_id,
            job_id=payload.job_id,
            deliverable_id=payload.deliverable_id,
            note=payload.note,
        )
        await session.commit()
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await session.refresh(artifact)
    return artifact


@router.get("/deliverables/{deliverable_id}/artifacts", response_model=list[ArtifactRead])
async def list_deliverable_artifacts(
    deliverable_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[Artifact]:
    result = await session.scalars(
        select(Artifact)
        .where(
            Artifact.workspace_id == context.workspace_id,
            Artifact.deliverable_id == deliverable_id,
        )
        .order_by(Artifact.created_at.desc())
    )
    return list(result.all())


@router.get("/experiment-specs/{artifact_id}", response_model=ArtifactRead)
async def read_experiment_spec(
    artifact_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> Artifact:
    artifact = await session.scalar(
        select(Artifact).where(
            Artifact.id == artifact_id,
            Artifact.workspace_id == context.workspace_id,
            Artifact.kind == "experiment_spec",
        )
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Experiment specification not found")
    return artifact


@router.post(
    "/external-jobs",
    response_model=ExternalJobRead,
    status_code=status.HTTP_201_CREATED,
)
async def submit_external_job(
    payload: ExternalJobSubmit,
    session: SessionDep,
    context: ContextDep,
) -> ExternalJob:
    try:
        job = await submit_experiment_job(
            session,
            workspace_id=context.workspace_id,
            artifact_id=payload.artifact_id,
            hf_connection_id=payload.hf_connection_id,
            wandb_connection_id=payload.wandb_connection_id,
        )
        await session.commit()
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await session.refresh(job)
    return job


@router.get("/external-jobs", response_model=list[ExternalJobRead])
async def list_external_jobs(
    session: SessionDep,
    context: ContextDep,
    project_id: uuid.UUID | None = None,
    issue_id: uuid.UUID | None = None,
    suite_artifact_id: uuid.UUID | None = None,
) -> list[ExternalJob]:
    query = select(ExternalJob).where(ExternalJob.workspace_id == context.workspace_id)
    if project_id is not None:
        query = query.where(ExternalJob.project_id == project_id)
    if issue_id is not None:
        query = query.where(ExternalJob.issue_id == issue_id)
    if suite_artifact_id is not None:
        query = query.where(ExternalJob.suite_artifact_id == suite_artifact_id)
    result = await session.scalars(query.order_by(ExternalJob.created_at.desc()).limit(100))
    return list(result.all())


@router.get("/external-jobs/{job_id}", response_model=ExternalJobRead)
async def read_external_job(
    job_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ExternalJob:
    return await _job(session, context.workspace_id, job_id)


@router.post("/external-jobs/{job_id}/sync", response_model=ExternalJobRead)
async def sync_external_job_route(
    job_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ExternalJob:
    job = await _job(session, context.workspace_id, job_id)
    try:
        await sync_external_job(session, job)
        await session.commit()
    except Exception as exc:
        await session.rollback()
        raise HTTPException(status_code=502, detail=f"Job sync failed: {exc}") from exc
    await session.refresh(job)
    return job


@router.post(
    "/external-jobs/{job_id}/retry",
    response_model=ExternalJobRead,
    status_code=status.HTTP_201_CREATED,
)
async def retry_external_job_route(
    job_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ExternalJob:
    job = await _job(session, context.workspace_id, job_id)
    try:
        retry = await retry_external_job(session, job)
        await session.commit()
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await session.refresh(retry)
    return retry


@router.post("/external-jobs/{job_id}/cancel", response_model=ExternalJobRead)
async def cancel_external_job_route(
    job_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> ExternalJob:
    job = await _job(session, context.workspace_id, job_id)
    try:
        await cancel_external_job(session, job)
        await session.commit()
    except Exception as exc:
        await session.rollback()
        raise HTTPException(status_code=502, detail=f"Job cancellation failed: {exc}") from exc
    await session.refresh(job)
    return job


@router.get("/external-jobs/{job_id}/logs")
async def external_job_logs(
    job_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> dict[str, str]:
    job = await _job(session, context.workspace_id, job_id)
    return {"logs": job.logs_tail}
