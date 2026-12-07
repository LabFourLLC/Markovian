from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_health(client) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_project_issue_and_board_flow(client) -> None:
    created = await client.post(
        "/api/v1/projects",
        json={
            "key": "CV",
            "name": "Computer Vision",
            "description": "Train and evaluate vision models.",
        },
    )
    assert created.status_code == 201, created.text
    project = created.json()

    board_response = await client.get(f"/api/v1/projects/{project['id']}/board")
    assert board_response.status_code == 200
    board = board_response.json()
    assert len(board["states"]) == 6
    backlog = board["states"][0]

    issue_response = await client.post(
        f"/api/v1/projects/{project['id']}/issues",
        json={
            "title": "Establish evaluation baseline",
            "description": "Record dataset and metric versions.",
            "state_id": backlog["id"],
            "priority": "high",
            "estimate": 3,
        },
    )
    assert issue_response.status_code == 201, issue_response.text
    issue = issue_response.json()
    assert issue["number"] == 1

    moved = await client.patch(
        f"/api/v1/issues/{issue['id']}",
        json={"state_id": board["states"][2]["id"]},
    )
    assert moved.status_code == 200
    assert moved.json()["state_id"] == board["states"][2]["id"]

    duplicate = await client.post(
        "/api/v1/projects",
        json={"key": "CV", "name": "Duplicate", "description": ""},
    )
    assert duplicate.status_code == 409

    deleted = await client.delete(f"/api/v1/issues/{issue['id']}")
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/issues/{issue['id']}")).status_code == 404
    board_after_delete = (await client.get(f"/api/v1/projects/{project['id']}/board")).json()
    assert board_after_delete["issues"] == []


@pytest.mark.asyncio
async def test_milestones_and_deliverables_can_be_updated(client) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "MD", "name": "Milestone editing", "description": ""},
        )
    ).json()
    milestone = (
        await client.post(
            f"/api/v1/projects/{project['id']}/milestones",
            json={
                "title": "First slice",
                "description": "Initial outcome",
                "due_date": None,
                "position": 0,
            },
        )
    ).json()
    assert milestone["status"] == "planned"

    updated_milestone = await client.patch(
        f"/api/v1/projects/{project['id']}/milestones/{milestone['id']}",
        json={"title": "First vertical slice", "status": "in_progress"},
    )
    assert updated_milestone.status_code == 200, updated_milestone.text
    assert updated_milestone.json()["title"] == "First vertical slice"
    assert updated_milestone.json()["status"] == "in_progress"

    deliverable = (
        await client.post(
            f"/api/v1/projects/{project['id']}/deliverables",
            json={
                "title": "Working baseline",
                "description": "",
                "acceptance_criteria": "Tests pass",
                "milestone_id": milestone["id"],
                "position": 0,
            },
        )
    ).json()
    assert deliverable["status"] == "planned"

    updated_deliverable = await client.patch(
        f"/api/v1/projects/{project['id']}/deliverables/{deliverable['id']}",
        json={
            "status": "completed",
            "acceptance_criteria": "Tests and smoke evaluation pass",
            "milestone_id": None,
        },
    )
    assert updated_deliverable.status_code == 200, updated_deliverable.text
    assert updated_deliverable.json()["status"] == "completed"
    assert updated_deliverable.json()["acceptance_criteria"] == (
        "Tests and smoke evaluation pass"
    )
    assert updated_deliverable.json()["milestone_id"] is None

    invalid = await client.patch(
        f"/api/v1/projects/{project['id']}/deliverables/{deliverable['id']}",
        json={"milestone_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert invalid.status_code == 422

    missing = await client.patch(
        f"/api/v1/projects/{project['id']}/milestones/"
        "00000000-0000-0000-0000-000000000000",
        json={"status": "completed"},
    )
    assert missing.status_code == 404
