from __future__ import annotations

import hashlib
import hmac
import json
import uuid

import pytest
from sqlalchemy import select

from control_center.agents.runtime import FakeAgentRuntime
from control_center.models import (
    AgentDefinition,
    AgentRun,
    Artifact,
    ExternalPullRequest,
    ExternalResource,
    IntegrationConnection,
    PullRequestFeedback,
    WebhookDelivery,
)
from control_center.services.github import encrypt_app_secrets
from control_center.worker import RunWorker


async def _project_and_issue(client, key: str = "PR") -> tuple[dict, dict]:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": key, "name": "PR sync", "description": ""},
        )
    ).json()
    issue = (
        await client.post(
            f"/api/v1/projects/{project['id']}/issues",
            json={"title": "Synchronize pull requests", "priority": "high"},
        )
    ).json()
    return project, issue


async def _repository(session_factory, workspace_id: str) -> tuple[uuid.UUID, uuid.UUID]:
    async with session_factory() as session:
        connection = IntegrationConnection(
            workspace_id=uuid.UUID(workspace_id),
            provider="github",
            name="Test GitHub",
            status="active",
            config={"app_id": "1", "installation_id": "4242"},
            secret_ciphertext=encrypt_app_secrets(
                private_key="unused",
                webhook_secret="secret",
                client_secret=None,
            ),
        )
        session.add(connection)
        await session.flush()
        repository = ExternalResource(
            workspace_id=uuid.UUID(workspace_id),
            connection_id=connection.id,
            provider="github",
            resource_type="repository",
            external_id="100",
            name="example/repository",
            url="https://github.com/example/repository",
            resource_metadata={"default_branch": "main"},
        )
        session.add(repository)
        await session.commit()
        return connection.id, repository.id


class FakeGitHubConnector:
    async def request(self, connection, method, path, **kwargs):
        if path.endswith("/pulls/7"):
            return {
                "id": 700,
                "number": 7,
                "html_url": "https://github.com/example/repository/pull/7",
                "title": "Agent changes",
                "state": "open",
                "draft": False,
                "merged": False,
                "head": {"ref": "agent/1-abcd", "sha": "abc123"},
                "base": {"ref": "main"},
                "created_at": "2026-12-05T10:00:00Z",
                "updated_at": "2026-12-05T10:05:00Z",
            }
        if path.endswith("/check-runs?per_page=100"):
            return {
                "check_runs": [
                    {
                        "id": 1,
                        "name": "pytest",
                        "status": "completed",
                        "conclusion": "failure",
                        "html_url": "https://github.com/example/repository/runs/1",
                    },
                    {
                        "id": 2,
                        "name": "lint",
                        "status": "completed",
                        "conclusion": "success",
                        "html_url": "https://github.com/example/repository/runs/2",
                    },
                ]
            }
        if path.endswith("/reviews?per_page=100&page=1"):
            return [
                {
                    "id": 10,
                    "state": "CHANGES_REQUESTED",
                    "body": "Please handle the edge case.",
                    "user": {"login": "reviewer"},
                    "submitted_at": "2026-12-05T10:04:00Z",
                    "html_url": "https://github.com/example/repository/pull/7#review-10",
                }
            ]
        if path.endswith("/pulls/7/comments?per_page=100&page=1"):
            return [
                {
                    "id": 11,
                    "body": "This branch misses an empty input.",
                    "path": "app.py",
                    "line": 12,
                    "user": {"login": "reviewer"},
                    "created_at": "2026-12-05T10:04:30Z",
                    "html_url": "https://github.com/example/repository/pull/7#comment-11",
                }
            ]
        if path.endswith("/issues/7/comments?per_page=100&page=1"):
            return []
        raise AssertionError(f"Unexpected GitHub request: {method} {path}")


@pytest.mark.asyncio
async def test_sync_pull_request_and_create_approved_continuation(
    client, session_factory, monkeypatch
) -> None:
    project, issue = await _project_and_issue(client)
    connection_id, repository_id = await _repository(session_factory, project["workspace_id"])
    async with session_factory() as session:
        definition = await session.scalar(
            select(AgentDefinition).where(
                AgentDefinition.slug == "software-engineer")
        )
        plan = Artifact(
            workspace_id=uuid.UUID(project["workspace_id"]),
            issue_id=uuid.UUID(issue["id"]),
            kind="implementation_plan",
            name="Approved plan",
            content="# Approved plan",
            approval_status="approved",
        )
        session.add(plan)
        await session.flush()
        run = AgentRun(
            workspace_id=uuid.UUID(project["workspace_id"]),
            project_id=uuid.UUID(project["id"]),
            issue_id=uuid.UUID(issue["id"]),
            agent_definition_id=definition.id,
            agent_slug="software-engineer",
            mode="execute",
            status="succeeded",
            prompt="Execute",
            source_artifact_id=plan.id,
            plan_snapshot=plan.content,
            plan_content_hash=hashlib.sha256(
                plan.content.encode()).hexdigest(),
        )
        session.add(run)
        await session.flush()
        pull_request = ExternalPullRequest(
            workspace_id=uuid.UUID(project["workspace_id"]),
            project_id=uuid.UUID(project["id"]),
            issue_id=uuid.UUID(issue["id"]),
            run_id=run.id,
            connection_id=connection_id,
            repository_id=repository_id,
            provider="github",
            number=7,
            url="https://github.com/example/repository/pull/7",
            title="Agent changes",
            state="open",
            head_branch="agent/1-abcd",
            base_branch="main",
        )
        session.add(pull_request)
        await session.commit()
        pull_request_id = pull_request.id

    monkeypatch.setattr(
        "control_center.services.pull_requests.get_git_connector",
        lambda _provider: FakeGitHubConnector(),
    )
    synced = await client.post(f"/api/v1/pull-requests/{pull_request_id}/sync")
    assert synced.status_code == 200, synced.text
    assert synced.json()["checks_status"] == "failing"
    assert synced.json()["checks_summary"] == {
        "total": 2,
        "passing": 1,
        "failing": 1,
        "pending": 0,
    }
    assert synced.json()["review_status"] == "changes_requested"
    assert synced.json()["head_sha"] == "abc123"

    feedback = (await client.get(f"/api/v1/pull-requests/{pull_request_id}/feedback")).json()
    assert {item["kind"] for item in feedback} == {"review", "review_comment"}

    continuation = await client.post(
        f"/api/v1/pull-requests/{pull_request_id}/continuations",
        json={
            "feedback_ids": [feedback[0]["id"]],
            "prompt": "Fix the empty-input edge case.",
        },
    )
    assert continuation.status_code == 201, continuation.text
    payload = continuation.json()
    assert payload["run"]["status"] == "awaiting_approval"
    assert payload["run"]["mode"] == "revise"
    assert payload["approval_artifact"]["approval_status"] == "draft"

    decision = await client.post(
        f"/api/v1/artifacts/{payload['approval_artifact']['id']}/decision",
        json={"decision": "approve"},
    )
    assert decision.status_code == 200, decision.text
    approved_run = (await client.get(f"/api/v1/agent-runs/{payload['run']['id']}")).json()
    assert approved_run["status"] == "queued"
    assert approved_run["pull_request_id"] == str(pull_request_id)

    async with session_factory() as session:
        stored = await session.get(AgentRun, uuid.UUID(payload["run"]["id"]))
        assert stored.tool_scope["branch"] == "agent/1-abcd"
        assert stored.plan_snapshot == "# Approved plan"


@pytest.mark.asyncio
async def test_webhook_is_verified_deduplicated_and_processed(client, session_factory) -> None:
    project, _issue = await _project_and_issue(client, "HOOK")
    await _repository(session_factory, project["workspace_id"])
    payload = {
        "action": "opened",
        "installation": {"id": 4242},
        "repository": {
            "id": 100,
            "full_name": "example/repository",
            "html_url": "https://github.com/example/repository",
        },
        "pull_request": {
            "id": 701,
            "number": 8,
            "html_url": "https://github.com/example/repository/pull/8",
            "title": "Webhook PR",
            "state": "open",
            "draft": True,
            "head": {"ref": "agent/2-efgh", "sha": "def456"},
            "base": {"ref": "main"},
        },
    }
    body = json.dumps(payload).encode()
    signature = "sha256=" + \
        hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    delivery_id = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "X-GitHub-Event": "pull_request",
        "X-GitHub-Delivery": delivery_id,
        "X-Hub-Signature-256": signature,
    }
    accepted = await client.post(
        "/api/v1/integrations/github/webhook", content=body, headers=headers
    )
    assert accepted.status_code == 200, accepted.text
    duplicate = await client.post(
        "/api/v1/integrations/github/webhook", content=body, headers=headers
    )
    assert duplicate.json()["status"] == "duplicate"

    worker = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=session_factory)
    assert await worker.process_pending_webhooks() == 1
    async with session_factory() as session:
        pull_request = await session.scalar(
            select(ExternalPullRequest).where(ExternalPullRequest.number == 8)
        )
        assert pull_request is not None
        assert pull_request.head_branch == "agent/2-efgh"
        deliveries = (
            await session.scalars(
                select(WebhookDelivery).where(
                    WebhookDelivery.delivery_id == delivery_id)
            )
        ).all()
        assert len(deliveries) == 1
        assert deliveries[0].status == "processed"
        rejected = await client.post(
            "/api/v1/integrations/github/webhook",
            content=body,
            headers={**headers, "X-Hub-Signature-256": "sha256=invalid"},
        )
        assert rejected.status_code == 401
        feedback = (
            await session.scalars(
                select(PullRequestFeedback).where(
                    PullRequestFeedback.pull_request_id == pull_request.id
                )
            )
        ).all()
        assert feedback == []
