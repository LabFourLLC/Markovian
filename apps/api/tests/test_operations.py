from __future__ import annotations

import uuid

import pytest

from control_center.models import AgentRun, Artifact


@pytest.mark.asyncio
async def test_run_center_pagination_cancel_retry_and_inbox(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "OPS", "name": "Operations", "description": ""},
        )
    ).json()
    created_ids = []
    for prompt in ("First run", "Second run"):
        response = await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "mode": "plan",
                "prompt": prompt,
            },
        )
        assert response.status_code == 201, response.text
        created_ids.append(response.json()["id"])

    page = await client.get("/api/v1/agent-runs/page?limit=1")
    assert page.status_code == 200, page.text
    assert len(page.json()["items"]) == 1
    assert page.json()["next_cursor"]
    next_page = await client.get(
        f"/api/v1/agent-runs/page?limit=1&cursor={page.json()['next_cursor']}"
    )
    assert next_page.status_code == 200, next_page.text
    assert next_page.json()["items"][0]["id"] != page.json()["items"][0]["id"]

    cancelled = await client.post(f"/api/v1/agent-runs/{created_ids[0]}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancel_requested_at"]
    events = (await client.get(f"/api/v1/agent-runs/{created_ids[0]}/events")).json()
    assert any(event["type"] == "run.cancelled" for event in events)

    retry = await client.post(f"/api/v1/agent-runs/{created_ids[0]}/retry")
    assert retry.status_code == 201, retry.text
    assert retry.json()["status"] == "queued"
    assert retry.json()["retry_of_run_id"] == created_ids[0]

    from control_center.agents.runtime import FakeAgentRuntime
    from control_center.worker import RunWorker

    worker = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=session_factory)
    await worker.execute(uuid.UUID(retry.json()["id"]))
    retried = (await client.get(f"/api/v1/agent-runs/{retry.json()['id']}")).json()
    assert retried["status"] == "succeeded"
    retry_events = (await client.get(f"/api/v1/agent-runs/{retry.json()['id']}/events")).json()
    sequences = [event["sequence"] for event in retry_events]
    assert sequences == sorted(set(sequences))
    assert sequences[0] == 1

    async with session_factory() as session:
        failed = await session.get(AgentRun, uuid.UUID(created_ids[1]))
        failed.status = "failed"
        failed.error = "Synthetic failure"
        await session.commit()
    inbox = await client.get("/api/v1/inbox")
    assert inbox.status_code == 200, inbox.text
    assert any(
        item["kind"] == "run_failed" and item["run_id"] == created_ids[1] for item in inbox.json()
    )


@pytest.mark.asyncio
async def test_worker_rejects_changed_execution_plan(client, session_factory) -> None:
    from control_center.agents.runtime import FakeAgentRuntime
    from control_center.worker import RunWorker

    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "SNAP", "name": "Snapshot", "description": ""},
        )
    ).json()
    issue = (
        await client.post(
            f"/api/v1/projects/{project['id']}/issues",
            json={"title": "Protect approved scope", "priority": "high"},
        )
    ).json()
    async with session_factory() as session:
        plan = Artifact(
            workspace_id=uuid.UUID(project["workspace_id"]),
            issue_id=uuid.UUID(issue["id"]),
            kind="implementation_plan",
            name="Approved plan",
            content="# Original approved plan",
            approval_status="approved",
        )
        session.add(plan)
        await session.commit()
        plan_id = plan.id

    execution = await client.post(
        "/api/v1/agent-runs",
        json={
            "agent_slug": "software-engineer",
            "project_id": project["id"],
            "issue_id": issue["id"],
            "plan_artifact_id": str(plan_id),
            "mode": "execute",
            "prompt": "Execute the approved plan.",
        },
    )
    assert execution.status_code == 201, execution.text
    changed = await client.patch(
        f"/api/v1/artifacts/{plan_id}",
        json={"content": "# Changed after queueing"},
    )
    assert changed.json()["approval_status"] == "draft"

    worker = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=session_factory)
    await worker.execute(uuid.UUID(execution.json()["id"]))
    stored = (await client.get(f"/api/v1/agent-runs/{execution.json()['id']}")).json()
    assert stored["status"] == "failed"
    assert "not approved" in stored["error"]
