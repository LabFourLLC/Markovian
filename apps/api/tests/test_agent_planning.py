from __future__ import annotations

import uuid

import pytest

from control_center.agents.runtime import FakeAgentRuntime
from control_center.models import AgentRun
from control_center.worker import RunWorker


@pytest.mark.asyncio
async def test_project_planner_proposes_and_approval_applies(client, session_factory) -> None:
    project_response = await client.post(
        "/api/v1/projects",
        json={"key": "AGENT", "name": "Agent Planning",
              "description": "Prove the loop."},
    )
    project = project_response.json()

    run_response = await client.post(
        "/api/v1/agent-runs",
        json={
            "agent_slug": "project-planner",
            "project_id": project["id"],
            "mode": "plan",
            "prompt": "Plan the first thin vertical slice.",
        },
    )
    assert run_response.status_code == 201, run_response.text
    run_id = run_response.json()["id"]

    worker = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=session_factory)
    claimed = await worker.claim_next_run()
    assert str(claimed) == run_id
    await worker.execute(claimed)

    completed_response = await client.get(f"/api/v1/agent-runs/{run_id}")
    assert completed_response.json()["status"] == "succeeded"
    assert completed_response.json()["response"]

    events_response = await client.get(f"/api/v1/agent-runs/{run_id}/events")
    events = events_response.json()
    proposal_event = next(
        event for event in events if event["type"] == "proposal.created")
    proposal_id = proposal_event["payload"]["proposal_id"]

    proposal_response = await client.get(f"/api/v1/proposals/{proposal_id}")
    proposal = proposal_response.json()
    assert proposal["status"] == "pending"

    pending = (
        await client.get(f"/api/v1/proposals?project_id={project['id']}&status=pending")
    ).json()
    assert len(pending) == 1
    assert pending[0]["id"] == proposal_id
    assert len(proposal["operations"]) == 3

    decision = await client.post(
        f"/api/v1/proposals/{proposal_id}/decision",
        json={"decision": "approve"},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "applied"

    board = (await client.get(f"/api/v1/projects/{project['id']}/board")).json()
    milestones = (await client.get(f"/api/v1/projects/{project['id']}/milestones")).json()
    deliverables = (await client.get(f"/api/v1/projects/{project['id']}/deliverables")).json()
    assert len(board["issues"]) == 1
    assert len(milestones) == 1
    assert len(deliverables) == 1


@pytest.mark.asyncio
async def test_issue_planning_saves_artifact(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "PLAN", "name": "Issue Planning", "description": ""},
        )
    ).json()
    issue = (
        await client.post(
            f"/api/v1/projects/{project['id']}/issues",
            json={"title": "Add repository-aware planning", "priority": "high"},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "software-engineer",
                "project_id": project["id"],
                "issue_id": issue["id"],
                "prompt": "Plan this issue.",
                "mode": "plan",
            },
        )
    ).json()

    worker = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=session_factory)
    await worker.execute(uuid.UUID(run["id"]))

    artifacts = (await client.get(f"/api/v1/issues/{issue['id']}/artifacts")).json()
    assert len(artifacts) == 1
    assert artifacts[0]["kind"] == "implementation_plan"
    assert artifacts[0]["run_id"] == run["id"]
    assert artifacts[0]["content"]

    edited = await client.patch(
        f"/api/v1/artifacts/{artifacts[0]['id']}",
        json={"name": "Edited plan", "content": "# Edited plan\n\nNew content."},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "Edited plan"
    assert edited.json()["content"].startswith("# Edited plan")
    assert edited.json()["approval_status"] == "draft"

    approved = await client.post(
        f"/api/v1/artifacts/{artifacts[0]['id']}/decision",
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["approval_status"] == "approved"

    execution = await client.post(
        "/api/v1/agent-runs",
        json={
            "agent_slug": "software-engineer",
            "project_id": project["id"],
            "issue_id": issue["id"],
            "plan_artifact_id": artifacts[0]["id"],
            "prompt": "Execute the approved plan.",
            "mode": "execute",
        },
    )
    assert execution.status_code == 201, execution.text
    assert execution.json()["source_artifact_id"] == artifacts[0]["id"]
    assert execution.json()["mode"] == "execute"


@pytest.mark.asyncio
async def test_worker_recovers_interrupted_runs(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "REC", "name": "Recovery", "description": ""},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "prompt": "Leave this running.",
                "mode": "plan",
            },
        )
    ).json()
    async with session_factory() as session:
        stored = await session.get(AgentRun, uuid.UUID(run["id"]))
        stored.status = "running"
        await session.commit()

    worker = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=session_factory)
    await worker.recover_interrupted_runs()

    recovered = (await client.get(f"/api/v1/agent-runs/{run['id']}")).json()
    assert recovered["status"] == "failed"
    assert "restarted" in recovered["error"]


@pytest.mark.asyncio
async def test_rejected_proposal_does_not_change_project(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "REJ", "name": "Reject Plan", "description": ""},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "prompt": "Propose something.",
                "mode": "plan",
            },
        )
    ).json()
    worker = RunWorker(runtime=FakeAgentRuntime(),
                       session_factory=session_factory)
    await worker.execute(uuid.UUID(run["id"]))
    events = (await client.get(f"/api/v1/agent-runs/{run['id']}/events")).json()
    proposal_id = next(
        event["payload"]["proposal_id"] for event in events if event["type"] == "proposal.created"
    )

    response = await client.post(
        f"/api/v1/proposals/{proposal_id}/decision",
        json={"decision": "reject", "reason": "Not the right scope"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    board = (await client.get(f"/api/v1/projects/{project['id']}/board")).json()
    assert board["issues"] == []
