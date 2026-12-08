from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from control_center.models import (
    ExternalResource,
    IntegrationConnection,
    ProjectResourceLink,
    Workspace,
)
from control_center.services.github import (
    encrypt_app_secrets,
    list_installation_repositories,
    verify_webhook_signature,
)


@pytest.mark.asyncio
async def test_manifest_and_webhook_signature(client) -> None:
    manifest_response = await client.get("/api/v1/integrations/github/manifest")
    assert manifest_response.status_code == 200
    payload = manifest_response.json()
    manifest_url = urlsplit(payload["url"])
    assert f"{manifest_url.scheme}://{manifest_url.netloc}{manifest_url.path}" == (
        "https://github.com/settings/apps/new"
    )
    assert parse_qs(manifest_url.query)["state"] == [payload["state"]]
    assert payload["manifest"]["default_permissions"]["contents"] == "write"
    # GitHub rejects this event in App manifest default_events.
    assert "installation_repositories" not in payload["manifest"]["default_events"]
    assert payload["webhook_enabled"] is False
    assert payload["manifest"]["hook_attributes"]["active"] is False
    assert payload["state"]

    secret = "webhook-secret"
    body = b'{"zen":"Keep it simple."}'
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(secret, body, signature)
    assert not verify_webhook_signature(secret, body, "sha256=bad")


@pytest.mark.asyncio
async def test_repository_discovery_and_project_link(client, session_factory, monkeypatch) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "GH", "name": "GitHub Project", "description": ""},
        )
    ).json()
    async with session_factory() as session:
        connection = IntegrationConnection(
            workspace_id=uuid.UUID(project["workspace_id"]),
            provider="github",
            name="Test GitHub",
            status="active",
            config={
                "app_id": "123",
                "installation_id": "456",
                "api_url": "https://api.github.com",
                "html_url": "https://github.com",
            },
            secret_ciphertext=encrypt_app_secrets(
                private_key="not-used-in-this-test",
                webhook_secret="secret",
                client_secret=None,
            ),
        )
        session.add(connection)
        await session.commit()
        connection_id = connection.id

    async def fake_repositories(_connection):
        return [
            {
                "id": 42,
                "full_name": "jacobrenn/PersonalCloud",
                "html_url": "https://github.com/jacobrenn/PersonalCloud",
                "private": True,
                "default_branch": "main",
                "language": "Python",
            }
        ]

    monkeypatch.setattr(
        "control_center.services.git_providers.list_installation_repositories",
        fake_repositories,
    )
    repositories_response = await client.get(f"/api/v1/integrations/{connection_id}/repositories")
    assert repositories_response.status_code == 200, repositories_response.text
    repository = repositories_response.json()[0]
    assert repository["name"] == "jacobrenn/PersonalCloud"

    link_response = await client.post(
        f"/api/v1/projects/{project['id']}/resources",
        json={"resource_id": repository["id"], "role": "primary"},
    )
    assert link_response.status_code == 201, link_response.text
    links = (await client.get(f"/api/v1/projects/{project['id']}/resources")).json()
    assert links[0]["resource"]["name"] == "jacobrenn/PersonalCloud"


@pytest.mark.asyncio
async def test_github_connection_can_be_deleted(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "DEL", "name": "Delete connection", "description": ""},
        )
    ).json()
    async with session_factory() as session:
        connection = IntegrationConnection(
            workspace_id=uuid.UUID(project["workspace_id"]),
            provider="github",
            name="Dangling GitHub",
            status="active",
            config={"app_id": "123", "installation_id": "404"},
        )
        session.add(connection)
        await session.flush()
        resource = ExternalResource(
            workspace_id=connection.workspace_id,
            connection_id=connection.id,
            provider="github",
            resource_type="repository",
            external_id="404",
            name="example/dangling",
            url="https://github.com/example/dangling",
            resource_metadata={},
        )
        session.add(resource)
        await session.flush()
        session.add(
            ProjectResourceLink(
                project_id=uuid.UUID(project["id"]),
                resource_id=resource.id,
                role="primary",
            )
        )
        await session.commit()
        connection_id = connection.id
        resource_id = resource.id

    deleted = await client.delete(f"/api/v1/integrations/{connection_id}")
    assert deleted.status_code == 204, deleted.text
    assert (await client.get("/api/v1/integrations")).json() == []
    links = await client.get(f"/api/v1/projects/{project['id']}/resources")
    assert links.json() == []
    async with session_factory() as session:
        assert await session.get(IntegrationConnection, connection_id) is None
        assert await session.get(ExternalResource, resource_id) is None

    async with session_factory() as session:
        session.add(
            IntegrationConnection(
                workspace_id=uuid.UUID(project["workspace_id"]),
                provider="huggingface",
                name="HF Jobs",
                status="active",
                config={},
            )
        )
        await session.commit()
        hf_id = (
            await session.scalars(
                select(IntegrationConnection).where(
                    IntegrationConnection.provider == "huggingface"
                )
            )
        ).one()
    rejected = await client.delete(f"/api/v1/integrations/{hf_id.id}")
    assert rejected.status_code == 409


@pytest.mark.asyncio
async def test_repository_discovery_refreshes_installation_token(monkeypatch) -> None:
    calls: list[bool] = []

    async def fake_installation_token(_connection, *, force_refresh: bool = False) -> str:
        calls.append(force_refresh)
        return "token"

    async def fake_github_request(_connection, _method, _path, **_kwargs):
        return {"repositories": []}

    monkeypatch.setattr(
        "control_center.services.github.installation_token", fake_installation_token
    )
    monkeypatch.setattr("control_center.services.github.github_request", fake_github_request)
    connection = IntegrationConnection(
        workspace_id=uuid.uuid4(),
        provider="github",
        name="Refresh test",
        status="active",
        config={},
    )
    assert await list_installation_repositories(connection) == []
    assert calls == [True]


@pytest.mark.asyncio
async def test_webhook_rejects_bad_signature(client, session_factory) -> None:
    async with session_factory() as session:
        workspace_id = await session.scalar(select(Workspace.id).limit(1))
        connection = IntegrationConnection(
            workspace_id=workspace_id,
            provider="github",
            name="Webhook GitHub",
            status="active",
            config={"app_id": "1", "installation_id": "999"},
            secret_ciphertext=encrypt_app_secrets(
                private_key="unused",
                webhook_secret="secret",
                client_secret=None,
            ),
        )
        session.add(connection)
        await session.commit()

    body = json.dumps({"installation": {"id": 999}, "action": "opened"})
    response = await client.post(
        "/api/v1/integrations/github/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": str(uuid.uuid4()),
            "X-Hub-Signature-256": "sha256=invalid",
        },
    )
    assert response.status_code == 401
