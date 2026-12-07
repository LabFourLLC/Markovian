from __future__ import annotations

import json
import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, select

from control_center.api.deps import ContextDep, SessionDep, require_roles
from control_center.config import get_settings
from control_center.models import (
    ExternalJob,
    ExternalPullRequest,
    ExternalPullRequestCheck,
    ExternalResource,
    IntegrationConnection,
    ProjectResourceLink,
    PullRequestFeedback,
    WebhookDelivery,
)
from control_center.schemas import (
    ExternalResourceRead,
    GitHubManifestRead,
    IntegrationConnectionRead,
    ProjectResourceLinkCreate,
    ProjectResourceLinkRead,
)
from control_center.services.git_providers import get_git_connector
from control_center.services.github import (
    GITHUB_COM_API,
    GITHUB_COM_HTML,
    connection_credentials,
    decode_manifest_state,
    encode_manifest_state,
    encrypt_app_secrets,
    exchange_manifest_code,
    invalidate_installation_token,
    manifest_payload,
    manifest_url,
    new_connection_name,
    repository_external_id,
    repository_name,
    repository_url,
    verify_webhook_signature,
)
from control_center.services.work import get_project

router = APIRouter(tags=["integrations"])


@router.get("/integrations", response_model=list[IntegrationConnectionRead])
async def list_integrations(
    session: SessionDep,
    context: ContextDep,
) -> list[IntegrationConnection]:
    result = await session.scalars(
        select(IntegrationConnection)
        .where(IntegrationConnection.workspace_id == context.workspace_id)
        .order_by(IntegrationConnection.created_at)
    )
    return list(result.all())


@router.get(
    "/integrations/github/manifest",
    response_model=GitHubManifestRead,
    dependencies=[Depends(require_roles("owner", "admin"))],
)
async def github_manifest(
    context: ContextDep,
    organization: str | None = None,
    api_url: str = GITHUB_COM_API,
    html_url: str = GITHUB_COM_HTML,
) -> GitHubManifestRead:
    state = encode_manifest_state(
        {
            "workspace_id": str(context.workspace_id),
            "api_url": api_url,
            "html_url": html_url,
            "organization": organization,
            "nonce": uuid.uuid4().hex,
        }
    )
    _, manifest, webhook_enabled = manifest_payload(
        workspace_slug=str(context.workspace_id)[:8],
        state=state,
    )
    return GitHubManifestRead(
        url=manifest_url(html_url, organization, state),
        manifest=manifest,
        state=state,
        webhook_enabled=webhook_enabled,
    )


@router.get("/integrations/github/manifest/callback")
async def github_manifest_callback(
    session: SessionDep,
    code: str,
    state: str,
) -> RedirectResponse:
    settings = get_settings()
    try:
        pending = decode_manifest_state(state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    api_url = str(pending["api_url"])
    html_url = str(pending["html_url"])
    try:
        app_data = await exchange_manifest_code(api_url, code)
    except Exception as exc:
        query = urlencode({"github_error": str(exc)[:500]})
        return RedirectResponse(f"{settings.frontend_base_url}/settings/integrations?{query}")

    connection = IntegrationConnection(
        workspace_id=uuid.UUID(pending["workspace_id"]),
        provider="github",
        name=str(app_data.get("name") or new_connection_name()),
        status="pending_installation",
        config={
            "app_id": str(app_data["id"]),
            "slug": app_data["slug"],
            "client_id": app_data.get("client_id"),
            "api_url": api_url,
            "html_url": html_url,
            "app_url": app_data.get("html_url"),
        },
        secret_ciphertext=encrypt_app_secrets(
            private_key=app_data["pem"],
            webhook_secret=app_data["webhook_secret"],
            client_secret=app_data.get("client_secret"),
        ),
    )
    session.add(connection)
    await session.commit()
    install_url = f"{html_url.rstrip('/')}/apps/{app_data['slug']}/installations/new"
    install_state = encode_manifest_state({"connection_id": str(connection.id)})
    return RedirectResponse(f"{install_url}?{urlencode({'state': install_state})}")


@router.get("/integrations/github/setup")
async def github_setup(
    session: SessionDep,
    installation_id: int,
    state: str,
) -> RedirectResponse:
    settings = get_settings()
    try:
        state_payload = decode_manifest_state(state)
        connection_id = uuid.UUID(str(state_payload["connection_id"]))
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail="Invalid installation state") from exc
    connection = await session.get(IntegrationConnection, connection_id)
    if connection is None or connection.provider != "github":
        raise HTTPException(status_code=404, detail="GitHub connection not found")
    connection.config = {
        **connection.config,
        "installation_id": str(installation_id),
    }
    connection.status = "active"
    await session.commit()
    query = urlencode({"github_connected": str(connection.id)})
    return RedirectResponse(f"{settings.frontend_base_url}/settings/integrations?{query}")


@router.post("/integrations/github/webhook")
async def github_webhook(request: Request, session: SessionDep) -> dict[str, str]:
    body = await request.body()
    try:
        payload = json.loads(body or b"{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

    installation_id = str(payload.get("installation", {}).get("id") or "")
    connections = (
        await session.scalars(
            select(IntegrationConnection).where(
                IntegrationConnection.provider == "github",
                IntegrationConnection.status == "active",
            )
        )
    ).all()
    connection = next(
        (
            item
            for item in connections
            if str(item.config.get("installation_id") or "") == installation_id
        ),
        None,
    )
    delivery_id = request.headers.get("x-github-delivery", "")
    event = request.headers.get("x-github-event", "unknown")
    if connection is None:
        return {"status": "ignored"}

    credentials = connection_credentials(connection)
    signature_valid = verify_webhook_signature(
        credentials.webhook_secret,
        body,
        request.headers.get("x-hub-signature-256"),
    )
    existing = await session.scalar(
        select(WebhookDelivery).where(
            WebhookDelivery.provider == "github",
            WebhookDelivery.delivery_id == delivery_id,
        )
    )
    if existing is not None:
        if not signature_valid:
            raise HTTPException(status_code=401, detail="Invalid webhook signature")
        if existing.signature_valid:
            return {"status": "duplicate"}
        # A correctly signed retry may replace an earlier rejected delivery.
        existing.workspace_id = connection.workspace_id
        existing.connection_id = connection.id
        existing.event = event
        existing.signature_valid = True
        existing.status = "received"
        existing.payload = payload
        existing.processing_attempts = 0
        existing.processing_error = None
        existing.processed_at = None
        await session.commit()
        return {"status": "accepted"}

    delivery = WebhookDelivery(
        workspace_id=connection.workspace_id,
        connection_id=connection.id,
        provider="github",
        delivery_id=delivery_id or uuid.uuid4().hex,
        event=event,
        signature_valid=signature_valid,
        status="received" if signature_valid else "rejected",
        payload=payload,
    )
    session.add(delivery)
    await session.commit()
    if not signature_valid:
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    if event in {"installation", "installation_repositories"}:
        invalidate_installation_token(connection.id)
    return {"status": "accepted"}


@router.delete(
    "/integrations/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles("owner", "admin"))],
)
async def delete_integration(
    connection_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> None:
    connection = await session.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.workspace_id == context.workspace_id,
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Connection not found")
    if connection.provider != "github":
        raise HTTPException(
            status_code=409,
            detail="Only GitHub connections can be deleted from this endpoint",
        )
    resource_ids = select(ExternalResource.id).where(
        ExternalResource.connection_id == connection.id
    )
    pull_request_ids = select(ExternalPullRequest.id).where(
        ExternalPullRequest.connection_id == connection.id
    )
    await session.execute(
        delete(ProjectResourceLink).where(
            ProjectResourceLink.resource_id.in_(resource_ids)
        )
    )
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
        delete(ExternalPullRequest).where(
            ExternalPullRequest.connection_id == connection.id
        )
    )
    await session.execute(
        delete(ExternalJob).where(ExternalJob.connection_id == connection.id)
    )
    await session.execute(
        delete(WebhookDelivery).where(WebhookDelivery.connection_id == connection.id)
    )
    await session.execute(
        delete(ExternalResource).where(ExternalResource.connection_id == connection.id)
    )
    invalidate_installation_token(connection.id)
    await session.delete(connection)
    await session.commit()


@router.get(
    "/integrations/{connection_id}/repositories",
    response_model=list[ExternalResourceRead],
)
async def list_repositories(
    connection_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[ExternalResource]:
    connection = await session.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.workspace_id == context.workspace_id,
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Connection not found")
    if connection.provider != "github" or connection.status != "active":
        raise HTTPException(status_code=409, detail="GitHub connection is not active")

    connector = get_git_connector(connection.provider)
    repositories = await connector.list_repositories(connection)
    resources: list[ExternalResource] = []
    for repository in repositories:
        external_id = repository_external_id(repository)
        resource = await session.scalar(
            select(ExternalResource).where(
                ExternalResource.connection_id == connection.id,
                ExternalResource.resource_type == "repository",
                ExternalResource.external_id == external_id,
            )
        )
        if resource is None:
            resource = ExternalResource(
                workspace_id=context.workspace_id,
                connection_id=connection.id,
                provider="github",
                resource_type="repository",
                external_id=external_id,
                name=repository_name(repository),
                url=repository_url(repository),
                resource_metadata={
                    "private": repository.get("private"),
                    "default_branch": repository.get("default_branch"),
                    "language": repository.get("language"),
                },
            )
            session.add(resource)
        else:
            resource.name = repository_name(repository)
            resource.url = repository_url(repository)
        resources.append(resource)
    await session.commit()
    return resources


@router.get(
    "/projects/{project_id}/resources",
    response_model=list[ProjectResourceLinkRead],
)
async def list_project_resources(
    project_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> list[ProjectResourceLinkRead]:
    await get_project(session, context.workspace_id, project_id)
    rows = await session.execute(
        select(ProjectResourceLink, ExternalResource)
        .join(ExternalResource, ExternalResource.id == ProjectResourceLink.resource_id)
        .where(ProjectResourceLink.project_id == project_id)
        .order_by(ProjectResourceLink.created_at)
    )
    return [
        ProjectResourceLinkRead(
            id=link.id,
            project_id=link.project_id,
            role=link.role,
            created_at=link.created_at,
            resource=ExternalResourceRead.model_validate(resource),
        )
        for link, resource in rows.all()
    ]


@router.post(
    "/projects/{project_id}/resources",
    response_model=ProjectResourceLinkRead,
    status_code=status.HTTP_201_CREATED,
)
async def link_project_resource(
    project_id: uuid.UUID,
    payload: ProjectResourceLinkCreate,
    session: SessionDep,
    context: ContextDep,
) -> ProjectResourceLinkRead:
    await get_project(session, context.workspace_id, project_id)
    resource = await session.scalar(
        select(ExternalResource).where(
            ExternalResource.id == payload.resource_id,
            ExternalResource.workspace_id == context.workspace_id,
        )
    )
    if resource is None:
        raise HTTPException(status_code=404, detail="External resource not found")
    link = ProjectResourceLink(
        project_id=project_id,
        resource_id=resource.id,
        role=payload.role,
    )
    session.add(link)
    try:
        await session.commit()
    except Exception as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Resource is already linked") from exc
    return ProjectResourceLinkRead(
        id=link.id,
        project_id=link.project_id,
        role=link.role,
        created_at=link.created_at,
        resource=ExternalResourceRead.model_validate(resource),
    )


@router.delete(
    "/projects/{project_id}/resources/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def unlink_project_resource(
    project_id: uuid.UUID,
    link_id: uuid.UUID,
    session: SessionDep,
    context: ContextDep,
) -> None:
    await get_project(session, context.workspace_id, project_id)
    link = await session.scalar(
        select(ProjectResourceLink).where(
            ProjectResourceLink.id == link_id,
            ProjectResourceLink.project_id == project_id,
        )
    )
    if link is None:
        raise HTTPException(status_code=404, detail="Resource link not found")
    await session.delete(link)
    await session.commit()
