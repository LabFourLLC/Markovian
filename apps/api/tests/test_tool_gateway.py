from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from control_center.models import AgentDefinition, AgentRun, Proposal, ToolInvocation
from control_center.services.capabilities import (
    ToolPolicyError,
    authorize_tool,
    issue_run_capability,
    resolve_capability,
    revoke_run_capability,
)
from control_center.tool_gateway import (
    _current_capability,
    project_get_context,
    project_propose_changeset,
)


@pytest.mark.asyncio
async def test_capability_is_scoped_to_agent_tools(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "CAP", "name": "Capabilities", "description": ""},
        )
    ).json()
    run_response = await client.post(
        "/api/v1/agent-runs",
        json={
            "agent_slug": "project-planner",
            "project_id": project["id"],
            "prompt": "Plan.",
            "mode": "plan",
        },
    )
    run_id = uuid.UUID(run_response.json()["id"])

    async with session_factory() as session:
        run = await session.get(AgentRun, run_id)
        definition = await session.get(AgentDefinition, run.agent_definition_id)
        token = await issue_run_capability(session, run, definition)
        run.status = "running"
        await session.commit()

        capability = await resolve_capability(session, token)
        assert capability is not None
        assert capability.run_id == run_id
        authorize_tool(capability, "project.get_context")
        authorize_tool(capability, "project.propose_changeset")
        with pytest.raises(ToolPolicyError):
            authorize_tool(capability, "workspace.write")
        with pytest.raises(ToolPolicyError):
            authorize_tool(capability, "project.apply_changeset")

        await revoke_run_capability(session, run)
        await session.commit()
        assert await resolve_capability(session, token) is None


@pytest.mark.asyncio
async def test_gateway_tools_create_proposals_and_audit(
    client, session_factory, monkeypatch
) -> None:
    import control_center.tool_gateway as gateway

    monkeypatch.setattr(gateway, "SessionLocal", session_factory)
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "GW", "name": "Gateway", "description": ""},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "prompt": "Plan.",
                "mode": "plan",
            },
        )
    ).json()

    async with session_factory() as session:
        stored_run = await session.get(AgentRun, uuid.UUID(run["id"]))
        definition = await session.get(AgentDefinition, stored_run.agent_definition_id)
        token = await issue_run_capability(session, stored_run, definition)
        stored_run.status = "running"
        await session.commit()
        capability = await resolve_capability(session, token)
        assert capability is not None

    context_token = _current_capability.set(capability)
    try:
        context = await project_get_context()
        assert context["project"]["key"] == "GW"
        result = await project_propose_changeset(
            summary="A gateway-created plan",
            operations=[
                {"type": "create_milestone", "ref": "m1", "title": "First slice"},
                {
                    "type": "create_issue",
                    "milestone_ref": "m1",
                    "title": "Verify gateway",
                },
            ],
        )
        assert result["operation_count"] == 2
    finally:
        _current_capability.reset(context_token)

    async with session_factory() as session:
        proposal = await session.scalar(select(Proposal))
        assert proposal is not None
        assert proposal.summary == "A gateway-created plan"
        invocations = (
            await session.scalars(select(ToolInvocation).order_by(ToolInvocation.started_at))
        ).all()
        assert [item.status for item in invocations] == ["succeeded", "succeeded"]


@pytest.mark.asyncio
async def test_tool_invocation_audit_accepts_list_results(client, session_factory) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": "AUD", "name": "Audit", "description": ""},
        )
    ).json()
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "project-planner",
                "project_id": project["id"],
                "prompt": "Plan.",
                "mode": "plan",
            },
        )
    ).json()
    async with session_factory() as session:
        session.add(
            ToolInvocation(
                workspace_id=uuid.UUID(run["workspace_id"]),
                run_id=uuid.UUID(run["id"]),
                tool_name="github.read_repository",
                arguments={"path": ""},
                status="succeeded",
                result=[{"name": "README.md", "type": "file"}],
            )
        )
        await session.commit()

    response = await client.get(f"/api/v1/agent-runs/{run['id']}/tool-invocations")
    assert response.status_code == 200, response.text
    assert response.json()[0]["result"] == [{"name": "README.md", "type": "file"}]
