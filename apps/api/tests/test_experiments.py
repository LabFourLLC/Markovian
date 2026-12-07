from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from control_center.models import (
    Artifact,
    ExternalJob,
    ExternalResource,
    IntegrationConnection,
    ProjectResourceLink,
    ToolInvocation,
)
from control_center.services.github import encrypt_app_secrets
from control_center.worker import RunWorker


class FakeHF:
    token = "hf-secret-token"

    def __init__(self) -> None:
        self.payload = None

    async def list_hardware(self):
        return [
            {
                "name": "cpu-basic",
                "unit_cost_usd": 0.001,
                "unit_label": "minute",
            }
        ]

    async def submit_job(self, payload):
        self.payload = payload
        return {
            "id": "hf-job-123",
            "url": "https://huggingface.co/jobs/test/hf-job-123",
            "stage": "SCHEDULING",
        }

    async def get_job(self, job_id):
        return {
            "id": job_id,
            "stage": "COMPLETED",
            "started_at": "2026-12-05T12:00:00Z",
            "finished_at": "2026-12-05T12:05:00Z",
        }

    async def get_logs(self, job_id, *, tail=200):
        return "epoch 1 loss=0.125"

    async def get_metrics(self, job_id):
        return {"cpu_usage_pct": 12.5}

    async def cancel_job(self, job_id):
        return None


class FakeWandb:
    async def get_run_summary(self, *, entity, project, run_id):
        return {
            "id": run_id,
            "state": "finished",
            "url": f"https://wandb.ai/{entity}/{project}/runs/{run_id}",
            "summary": {"accuracy": 0.91},
        }


class FakeGit:
    def __init__(self) -> None:
        self.calls = []

    async def get_access_token(self, connection):
        return "github-installation-token"

    async def request(self, connection, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if method == "GET" and path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "base-sha"}}
        if method == "POST" and path.endswith("/git/refs"):
            return {}
        if method == "GET" and "/contents/" in path:
            raise RuntimeError("404 not found")
        if method == "PUT" and "/contents/" in path:
            return {"commit": {"sha": "script-commit-sha"}}
        if method == "GET" and path.endswith("/pulls"):
            return []
        if method == "POST" and path.endswith("/pulls"):
            return {"html_url": "https://github.com/example/repo/pull/9"}
        if method == "GET" and "/commits/" in path:
            return {"sha": "resolved-source-sha"}
        raise AssertionError((method, path, kwargs))


async def _project_issue(client, key: str = "EXP") -> tuple[dict, dict]:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": key, "name": "Experiment project", "description": ""},
        )
    ).json()
    issue = (
        await client.post(
            f"/api/v1/projects/{project['id']}/issues",
            json={"title": "Run an experiment", "priority": "high"},
        )
    ).json()
    return project, issue


async def _repository(session_factory, workspace_id: str, project_id: str) -> str:
    async with session_factory() as session:
        connection = IntegrationConnection(
            workspace_id=uuid.UUID(workspace_id),
            provider="github",
            name="GitHub",
            status="active",
            config={"app_id": "1", "installation_id": "2"},
            secret_ciphertext=encrypt_app_secrets(
                private_key="unused",
                webhook_secret="secret",
                client_secret=None,
            ),
        )
        session.add(connection)
        await session.flush()
        resource = ExternalResource(
            workspace_id=uuid.UUID(workspace_id),
            connection_id=connection.id,
            provider="github",
            resource_type="repository",
            external_id="repo-1",
            name="example/repo",
            url="https://github.com/example/repo",
            resource_metadata={"private": True, "default_branch": "main"},
        )
        session.add(resource)
        await session.flush()
        session.add(ProjectResourceLink(project_id=uuid.UUID(project_id), resource_id=resource.id))
        await session.commit()
        return str(resource.id)


def _spec(repository_id: str, *, name: str = "Test experiment", budget: float = 0) -> dict:
    return {
        "name": name,
        "description": "Verify the experiment connector",
        "source": {
            "type": "inline",
            "repository_id": repository_id,
            "ref": "main",
            "script_path": "experiments/train.py",
            "working_directory": "",
            "command": ["python", "experiments/train.py"],
            "script": "print('hello experiment')\n",
            "commit": True,
            "branch": "agent/experiments/test",
            "base_branch": "main",
            "open_pull_request": True,
        },
        "runtime": {
            "image": "python:3.12",
            "flavor": "cpu-basic",
            "timeout_seconds": 600,
            "env": {"EPOCHS": "1"},
            "needs_hf_token": False,
        },
        "tracking": {
            "enabled": True,
            "entity": "team",
            "project": "experiments",
            "run_name": name,
            "group": "",
            "tags": ["test"],
        },
        "budget": {"max_cost_usd": budget},
    }


async def _connections(client) -> tuple[str, str]:
    hf = (
        await client.post(
            "/api/v1/integrations/huggingface",
            json={"name": "HF Jobs", "token": "hf-secret-token", "namespace": "team"},
        )
    ).json()
    wandb = (
        await client.post(
            "/api/v1/integrations/wandb",
            json={
                "name": "W&B",
                "api_key": "wandb-secret-key",
                "entity": "team",
                "base_url": "https://wandb.ai",
            },
        )
    ).json()
    return hf["id"], wandb["id"]


class ExperimentRuntime:
    async def stream(self, *, run, definition, prompt, capability_token=None, model_profile=None):
        yield {"type": "start", "run_id": "experiment-runtime"}
        yield {
            "type": "done",
            "response": (
                '{"name":"Agent experiment","spec":{"name":"Agent experiment",'
                '"source":{"type":"inline","script_path":"train.py",'
                '"script":"print(1)","commit":false},"runtime":{"flavor":"cpu-basic",'
                '"timeout_seconds":60},"tracking":{"enabled":false},"budget":{}}}'
            ),
            "messages": [],
        }


@pytest.mark.asyncio
async def test_experimenter_planning_creates_only_experiment_spec(client, session_factory) -> None:
    project, issue = await _project_issue(client, "AGEXP")
    run = (
        await client.post(
            "/api/v1/agent-runs",
            json={
                "agent_slug": "experimenter",
                "project_id": project["id"],
                "issue_id": issue["id"],
                "mode": "plan",
                "prompt": "Draft an experiment.",
            },
        )
    ).json()
    worker = RunWorker(runtime=ExperimentRuntime(), session_factory=session_factory)
    await worker.execute(uuid.UUID(run["id"]))
    artifacts = (await client.get(f"/api/v1/issues/{issue['id']}/artifacts")).json()
    assert [item["kind"] for item in artifacts] == ["experiment_spec"]
    assert artifacts[0]["name"] == "Experiment: Agent experiment"


@pytest.mark.asyncio
async def test_experiment_spec_commit_submit_and_reconcile(
    client, session_factory, monkeypatch
) -> None:
    project, issue = await _project_issue(client)
    repository_id = await _repository(session_factory, project["workspace_id"], project["id"])
    hf_id, wandb_id = await _connections(client)
    fake_hf = FakeHF()
    fake_git = FakeGit()
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for", lambda _connection: fake_hf
    )
    monkeypatch.setattr(
        "control_center.experiments.service.wandb_connector_for",
        lambda _connection: FakeWandb(),
    )
    monkeypatch.setattr(
        "control_center.experiments.service.get_git_connector",
        lambda _provider: fake_git,
    )

    created = await client.post(
        "/api/v1/experiment-specs",
        json={
            "issue_id": issue["id"],
            "name": "Experiment: Test",
            "spec": _spec(repository_id),
        },
    )
    assert created.status_code == 201, created.text
    artifact = created.json()
    approved = await client.post(
        f"/api/v1/artifacts/{artifact['id']}/decision",
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text

    submitted = await client.post(
        "/api/v1/external-jobs",
        json={
            "artifact_id": artifact["id"],
            "hf_connection_id": hf_id,
            "wandb_connection_id": wandb_id,
        },
    )
    assert submitted.status_code == 201, submitted.text
    job = submitted.json()
    assert job["external_id"] == "hf-job-123"
    assert job["script_commit_sha"] == "script-commit-sha"
    assert job["script_pr_url"] == "https://github.com/example/repo/pull/9"
    assert job["wandb_run_url"].endswith(job["wandb_run_id"])
    assert fake_hf.payload is not None
    assert "GITHUB_TOKEN" in fake_hf.payload["secrets"]
    assert "WANDB_API_KEY" in fake_hf.payload["secrets"]
    assert "git checkout script-commit-sha" in fake_hf.payload["command"][2]

    async with session_factory() as session:
        stored = await session.get(ExternalJob, uuid.UUID(job["id"]))
        assert stored is not None
        assert stored.spec_snapshot["source"]["script"] == "print('hello experiment')\n"
        invocation = await session.scalar(
            select(ToolInvocation).where(ToolInvocation.run_id == stored.run_id)
        )
        assert invocation is None or "secret" not in str(invocation.arguments).lower()
        artifact_row = await session.get(Artifact, uuid.UUID(artifact["id"]))
        assert artifact_row.artifact_metadata["script_commit"]["commit_sha"] == "script-commit-sha"

    synced = await client.post(f"/api/v1/external-jobs/{job['id']}/sync")
    assert synced.status_code == 200, synced.text
    assert synced.json()["status"] == "COMPLETED"
    assert synced.json()["metrics"]["wandb"]["accuracy"] == 0.91

    artifacts = (await client.get(f"/api/v1/issues/{issue['id']}/artifacts")).json()
    result = next(item for item in artifacts if item["kind"] == "experiment_result")
    assert "accuracy" in result["content"]
    assert "epoch 1 loss=0.125" in result["content"]


@pytest.mark.asyncio
async def test_experiment_budget_blocks_submission(client, session_factory, monkeypatch) -> None:
    project, issue = await _project_issue(client, "BUD")
    repository_id = await _repository(session_factory, project["workspace_id"], project["id"])
    hf_id, wandb_id = await _connections(client)
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: FakeHF(),
    )
    monkeypatch.setattr(
        "control_center.experiments.service.get_git_connector",
        lambda _provider: FakeGit(),
    )
    created = (
        await client.post(
            "/api/v1/experiment-specs",
            json={
                "issue_id": issue["id"],
                "name": "Over budget",
                "spec": _spec(repository_id, name="Over budget", budget=0.001),
            },
        )
    ).json()
    await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve"},
    )
    response = await client.post(
        "/api/v1/external-jobs",
        json={
            "artifact_id": created["id"],
            "hf_connection_id": hf_id,
            "wandb_connection_id": wandb_id,
        },
    )
    assert response.status_code == 409
    assert "exceeds approved budget" in response.json()["detail"]


@pytest.mark.asyncio
async def test_github_script_source_resolves_commit(client, session_factory, monkeypatch) -> None:
    project, issue = await _project_issue(client, "SRC")
    repository_id = await _repository(session_factory, project["workspace_id"], project["id"])
    hf_id, wandb_id = await _connections(client)
    fake_hf = FakeHF()
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for", lambda _connection: fake_hf
    )
    monkeypatch.setattr(
        "control_center.experiments.service.wandb_connector_for",
        lambda _connection: FakeWandb(),
    )
    monkeypatch.setattr(
        "control_center.experiments.service.get_git_connector",
        lambda _provider: FakeGit(),
    )
    spec = _spec(repository_id, name="GitHub source")
    spec["source"] = {
        "type": "github",
        "repository_id": repository_id,
        "ref": "main",
        "script_path": "train.py",
        "working_directory": "",
        "command": ["python", "train.py"],
        "script": None,
        "commit": False,
        "branch": None,
        "base_branch": "main",
        "open_pull_request": False,
    }
    created = (
        await client.post(
            "/api/v1/experiment-specs",
            json={"issue_id": issue["id"], "name": "GitHub source", "spec": spec},
        )
    ).json()
    await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve"},
    )
    submitted = await client.post(
        "/api/v1/external-jobs",
        json={
            "artifact_id": created["id"],
            "hf_connection_id": hf_id,
            "wandb_connection_id": wandb_id,
        },
    )
    assert submitted.status_code == 201, submitted.text
    assert submitted.json()["script_commit_sha"] == "resolved-source-sha"
    assert "git checkout resolved-source-sha" in fake_hf.payload["command"][2]


class _FailingSubmissionHF(FakeHF):
    async def submit_job(self, payload):
        raise RuntimeError("provider rejected hf-secret-token and wandb-secret-key")


class _UnavailableHF(FakeHF):
    async def get_job(self, job_id):
        raise RuntimeError("Hugging Face is temporarily unavailable")


class _FailingWandb:
    async def get_run_summary(self, *, entity, project, run_id):
        raise RuntimeError("W&B is temporarily unavailable")


def _standalone_inline_spec(*, name: str) -> dict:
    spec = _spec(str(uuid.uuid4()), name=name)
    spec["source"] = {
        "type": "inline",
        "repository_id": None,
        "ref": "main",
        "script_path": "train.py",
        "working_directory": "",
        "command": ["python", "train.py"],
        "script": "print('standalone')\n",
        "commit": False,
        "branch": None,
        "base_branch": "main",
        "open_pull_request": False,
    }
    return spec


@pytest.mark.asyncio
async def test_provider_submission_error_redacts_known_credentials(
    client, session_factory, monkeypatch
) -> None:
    _, issue = await _project_issue(client, "RED")
    hf_id, wandb_id = await _connections(client)
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: _FailingSubmissionHF(),
    )
    created = (
        await client.post(
            "/api/v1/experiment-specs",
            json={
                "issue_id": issue["id"],
                "name": "Redacted failure",
                "spec": _standalone_inline_spec(name="Redacted failure"),
            },
        )
    ).json()
    approved = await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve", "hf_connection_id": hf_id},
    )
    assert approved.status_code == 200, approved.text

    submitted = await client.post(
        "/api/v1/external-jobs",
        json={
            "artifact_id": created["id"],
            "hf_connection_id": hf_id,
            "wandb_connection_id": wandb_id,
        },
    )
    assert submitted.status_code == 201, submitted.text
    job = submitted.json()
    assert job["status"] == "ERROR"
    assert "hf-secret-token" not in job["error"]
    assert "wandb-secret-key" not in job["error"]
    assert "[REDACTED]" in job["error"]


@pytest.mark.asyncio
async def test_wandb_outage_does_not_block_hf_result_reconciliation(
    client, session_factory, monkeypatch
) -> None:
    _, issue = await _project_issue(client, "WBO")
    hf_id, wandb_id = await _connections(client)
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: FakeHF(),
    )
    monkeypatch.setattr(
        "control_center.experiments.service.wandb_connector_for",
        lambda _connection: _FailingWandb(),
    )
    created = (
        await client.post(
            "/api/v1/experiment-specs",
            json={
                "issue_id": issue["id"],
                "name": "W&B outage",
                "spec": _standalone_inline_spec(name="W&B outage"),
            },
        )
    ).json()
    await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve", "hf_connection_id": hf_id},
    )
    submitted = (
        await client.post(
            "/api/v1/external-jobs",
            json={
                "artifact_id": created["id"],
                "hf_connection_id": hf_id,
                "wandb_connection_id": wandb_id,
            },
        )
    ).json()

    synced = await client.post(f"/api/v1/external-jobs/{submitted['id']}/sync")
    assert synced.status_code == 200, synced.text
    assert synced.json()["status"] == "COMPLETED"
    assert synced.json()["metrics"]["cpu_usage_pct"] == 12.5
    assert "wandb" not in synced.json()["metrics"]

    artifacts = (await client.get(f"/api/v1/issues/{issue['id']}/artifacts")).json()
    result = next(item for item in artifacts if item["kind"] == "experiment_result")
    assert "Observed resource metrics" in result["content"]
    assert "Observed W&B summary" not in result["content"]


@pytest.mark.asyncio
async def test_hf_sync_outage_returns_bad_gateway_without_result_artifact(
    client, session_factory, monkeypatch
) -> None:
    _, issue = await _project_issue(client, "HFO")
    hf_id, wandb_id = await _connections(client)
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: _UnavailableHF(),
    )
    monkeypatch.setattr(
        "control_center.experiments.service.wandb_connector_for",
        lambda _connection: FakeWandb(),
    )
    created = (
        await client.post(
            "/api/v1/experiment-specs",
            json={
                "issue_id": issue["id"],
                "name": "HF outage",
                "spec": _standalone_inline_spec(name="HF outage"),
            },
        )
    ).json()
    await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve", "hf_connection_id": hf_id},
    )
    submitted = (
        await client.post(
            "/api/v1/external-jobs",
            json={
                "artifact_id": created["id"],
                "hf_connection_id": hf_id,
                "wandb_connection_id": wandb_id,
            },
        )
    ).json()

    synced = await client.post(f"/api/v1/external-jobs/{submitted['id']}/sync")
    assert synced.status_code == 502
    assert "Job sync failed" in synced.json()["detail"]
    artifacts = (await client.get(f"/api/v1/issues/{issue['id']}/artifacts")).json()
    assert not any(item["kind"] == "experiment_result" for item in artifacts)
