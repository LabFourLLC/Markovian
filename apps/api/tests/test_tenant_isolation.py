from __future__ import annotations

import uuid

import pytest

from control_center.models import (
    AgentDefinition,
    AgentRun,
    Artifact,
    Deliverable,
    ExternalJob,
    ExternalPullRequest,
    ExternalResource,
    IntegrationConnection,
    Issue,
    Membership,
    Project,
    ProjectResourceLink,
    User,
    WorkflowState,
    Workspace,
)


@pytest.mark.asyncio
async def test_workspace_scoped_reads_and_lists_do_not_leak(client, session_factory) -> None:
    async with session_factory() as session:
        workspace = Workspace(name="Other workspace", slug=f"other-{uuid.uuid4().hex[:8]}")
        session.add(workspace)
        await session.flush()
        user = User(
            email=f"other-{uuid.uuid4().hex[:8]}@example.com",
            display_name="Other User",
        )
        session.add(user)
        await session.flush()
        session.add(Membership(workspace_id=workspace.id, user_id=user.id, role="owner"))
        state = WorkflowState(
            workspace_id=workspace.id,
            name="Todo",
            category="unstarted",
            position=0,
        )
        session.add(state)
        await session.flush()
        project = Project(
            workspace_id=workspace.id,
            key="OTHER",
            name="Other workspace project",
        )
        session.add(project)
        await session.flush()
        issue = Issue(
            project_id=project.id,
            state_id=state.id,
            number=1,
            title="Other workspace issue",
        )
        session.add(issue)
        await session.flush()
        definition = AgentDefinition(
            workspace_id=workspace.id,
            slug="other-agent",
            revision=1,
            name="Other Agent",
            system_prompt="Other",
            allowed_tools=[],
            skills=[],
            approval_policy={},
        )
        session.add(definition)
        await session.flush()
        run = AgentRun(
            workspace_id=workspace.id,
            project_id=project.id,
            issue_id=issue.id,
            agent_definition_id=definition.id,
            agent_slug="other-agent",
            mode="plan",
            status="failed",
            prompt="Other private prompt",
            error="Other private error",
        )
        session.add(run)
        connection = IntegrationConnection(
            workspace_id=workspace.id,
            provider="github",
            name="Other GitHub",
            status="active",
            config={},
        )
        session.add(connection)
        await session.flush()
        resource = ExternalResource(
            workspace_id=workspace.id,
            connection_id=connection.id,
            provider="github",
            resource_type="repository",
            external_id="other-repo",
            name="other/repository",
        )
        session.add(resource)
        await session.flush()
        session.add(ProjectResourceLink(project_id=project.id, resource_id=resource.id))
        pull_request = ExternalPullRequest(
            workspace_id=workspace.id,
            project_id=project.id,
            issue_id=issue.id,
            connection_id=connection.id,
            repository_id=resource.id,
            provider="github",
            number=99,
            head_branch="agent/other",
            base_branch="main",
            title="Other PR",
        )
        session.add(pull_request)
        external_job = ExternalJob(
            workspace_id=workspace.id,
            project_id=project.id,
            issue_id=issue.id,
            connection_id=connection.id,
            provider="huggingface",
            name="Other job",
            status="SUBMITTING",
            idempotency_key=f"other-{uuid.uuid4()}",
            spec_snapshot={},
        )
        session.add(external_job)
        suite = Artifact(
            workspace_id=workspace.id,
            issue_id=issue.id,
            kind="experiment_suite",
            name="Other suite",
            content="{}",
            approval_status="approved",
        )
        deliverable = Deliverable(project_id=project.id, title="Other deliverable")
        session.add(suite)
        session.add(deliverable)
        await session.commit()
        ids = {
            "project": str(project.id),
            "issue": str(issue.id),
            "run": str(run.id),
            "pull_request": str(pull_request.id),
            "external_job": str(external_job.id),
            "suite": str(suite.id),
            "deliverable": str(deliverable.id),
        }

    for path in (
        f"/api/v1/projects/{ids['project']}",
        f"/api/v1/projects/{ids['project']}/board",
        f"/api/v1/projects/{ids['project']}/pull-requests",
        f"/api/v1/issues/{ids['issue']}",
        f"/api/v1/issues/{ids['issue']}/artifacts",
        f"/api/v1/issues/{ids['issue']}/pull-requests",
        f"/api/v1/agent-runs/{ids['run']}",
        f"/api/v1/pull-requests/{ids['pull_request']}",
        f"/api/v1/pull-requests/{ids['pull_request']}/feedback",
        f"/api/v1/external-jobs/{ids['external_job']}",
        f"/api/v1/external-jobs/{ids['external_job']}/logs",
        f"/api/v1/experiment-suites/{ids['suite']}",
        f"/api/v1/experiment-suites/{ids['suite']}/comparison",
    ):
        response = await client.get(path)
        assert response.status_code == 404, (path, response.text)

    continuation = await client.post(
        f"/api/v1/pull-requests/{ids['pull_request']}/continuations",
        json={"feedback_ids": [], "prompt": "Cross tenant"},
    )
    assert continuation.status_code == 404
    for action in ("sync", "retry", "cancel"):
        response = await client.post(f"/api/v1/external-jobs/{ids['external_job']}/{action}")
        assert response.status_code == 404
    suite_submit = await client.post(
        f"/api/v1/experiment-suites/{ids['suite']}/submit",
        json={},
    )
    assert suite_submit.status_code == 404
    promotion = await client.post(
        f"/api/v1/experiment-suites/{ids['suite']}/promote",
        json={
            "job_id": ids["external_job"],
            "deliverable_id": ids["deliverable"],
        },
    )
    assert promotion.status_code == 404

    runs = (await client.get("/api/v1/agent-runs")).json()
    assert all(item["id"] != ids["run"] for item in runs)
    inbox = (await client.get("/api/v1/inbox")).json()
    assert all(item["run_id"] != ids["run"] for item in inbox)
