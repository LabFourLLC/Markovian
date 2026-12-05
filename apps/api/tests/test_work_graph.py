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
