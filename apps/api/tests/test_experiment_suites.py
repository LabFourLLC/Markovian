from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import func, select

from control_center.models import ActivityEvent, Artifact, ExternalJob


class FakeHF:
    token = "hf-secret-token"

    def __init__(self) -> None:
        self.payloads: list[dict] = []
        self.counter = 0

    async def list_hardware(self):
        return [
            {
                "name": "cpu-basic",
                "unit_cost_usd": 0.001,
                "unit_label": "minute",
            }
        ]

    async def resolve_repo_revision(self, repo_type, repo_id, revision):
        return f"{repo_type}-resolved-sha"

    async def submit_job(self, payload):
        self.payloads.append(payload)
        self.counter += 1
        job_id = f"hf-suite-job-{self.counter}"
        return {
            "id": job_id,
            "url": f"https://huggingface.co/jobs/team/{job_id}",
            "stage": "SCHEDULING",
        }

    async def get_job(self, job_id):
        return {
            "id": job_id,
            "url": f"https://huggingface.co/jobs/team/{job_id}",
            "stage": "COMPLETED",
            "started_at": "2026-12-06T12:00:00Z",
            "finished_at": "2026-12-06T12:02:00Z",
        }

    async def get_logs(self, job_id, *, tail=200):
        return "training complete"

    async def get_metrics(self, job_id):
        return {"cpu_usage_pct": 10.0}

    async def list_bucket_files(self, bucket_id, *, prefix="", limit=200):
        return [
            {
                "path": f"{prefix}/metrics.json",
                "size": 128,
                "type": "file",
            }
        ]

    async def cancel_job(self, job_id):
        return None


class FakeWandb:
    def __init__(self) -> None:
        self.accuracy_by_run: dict[str, float] = {}

    async def get_run_summary(self, *, entity, project, run_id):
        return {
            "id": run_id,
            "state": "finished",
            "url": f"https://wandb.ai/{entity}/{project}/runs/{run_id}",
            "summary": {"accuracy": self.accuracy_by_run.get(run_id, 0.5)},
        }


def _suite_spec(*, max_total_cost_usd: float = 1.0) -> dict:
    return {
        "name": "Learning rate sweep",
        "description": "Compare two deterministic cases",
        "experiment": {
            "name": "Base trainer",
            "source": {
                "type": "inline",
                "repository_id": None,
                "ref": "main",
                "script_path": "train.py",
                "working_directory": "",
                "command": ["python", "train.py"],
                "script": "print('train')\n",
                "commit": False,
                "branch": None,
                "base_branch": "main",
                "open_pull_request": False,
            },
            "runtime": {
                "image": "python:3.12",
                "flavor": "cpu-basic",
                "timeout_seconds": 600,
                "env": {"BASE": "1"},
                "needs_hf_token": False,
            },
            "volumes": [
                {
                    "type": "model",
                    "source": "team/base-model",
                    "mode": "input",
                    "revision": "main",
                    "mount_path": "/models/base",
                },
                {
                    "type": "bucket",
                    "source": "team/results",
                    "mode": "output",
                    "mount_path": "/output",
                    "path": "sweeps",
                    "read_only": False,
                },
            ],
            "tracking": {
                "enabled": True,
                "entity": "team",
                "project": "experiments",
                "run_name": "",
                "group": "",
                "tags": ["suite"],
            },
            "budget": {"max_cost_usd": 0.5},
        },
        "cases": [
            {
                "key": "case_a",
                "name": "Repeated",
                "parameters": {"learning_rate": 0.1},
                "env": {"LEARNING_RATE": "0.1"},
            },
            {
                "key": "case_b",
                "name": "Repeated",
                "parameters": {"learning_rate": 0.2},
                "env": {"LEARNING_RATE": "0.2"},
            },
        ],
        "comparison": {"metric_key": "accuracy", "direction": "maximize"},
        "budget": {"max_total_cost_usd": max_total_cost_usd, "max_jobs": 5},
    }


async def _project_issue(client, key: str = "SUI") -> tuple[dict, dict]:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"key": key, "name": "Suite project", "description": ""},
        )
    ).json()
    issue = (
        await client.post(
            f"/api/v1/projects/{project['id']}/issues",
            json={"title": "Run a suite", "priority": "high"},
        )
    ).json()
    return project, issue


async def _connections(client) -> tuple[str, str]:
    hf = (
        await client.post(
            "/api/v1/integrations/huggingface",
            json={"name": "HF Jobs", "token": "hf-token", "namespace": "team"},
        )
    ).json()
    wandb = (
        await client.post(
            "/api/v1/integrations/wandb",
            json={
                "name": "W&B",
                "api_key": "wandb-key",
                "entity": "team",
                "base_url": "https://wandb.ai",
            },
        )
    ).json()
    return hf["id"], wandb["id"]


@pytest.mark.asyncio
async def test_experiment_suite_submit_compare_and_promote(
    client, session_factory, monkeypatch
) -> None:
    project, issue = await _project_issue(client)
    hf_id, wandb_id = await _connections(client)
    fake_hf = FakeHF()
    fake_wandb = FakeWandb()
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    monkeypatch.setattr(
        "control_center.experiments.suites.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    monkeypatch.setattr(
        "control_center.experiments.service.wandb_connector_for",
        lambda _connection: fake_wandb,
    )

    created_response = await client.post(
        "/api/v1/experiment-suites",
        json={
            "issue_id": issue["id"],
            "name": "Experiment suite: Learning rate sweep",
            "spec": _suite_spec(),
        },
    )
    assert created_response.status_code == 201, created_response.text
    suite_artifact = created_response.json()

    approved = await client.post(
        f"/api/v1/artifacts/{suite_artifact['id']}/decision",
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text
    approved_spec = approved.json()["content"]
    assert "model-resolved-sha" in approved_spec
    approval_history = approved.json()["artifact_metadata"]["approval_history"]
    assert approval_history[-1]["decision"] == "approved"
    assert approval_history[-1]["spec_hash"] == approved.json()["artifact_metadata"]["spec_hash"]

    submitted = await client.post(
        f"/api/v1/experiment-suites/{suite_artifact['id']}/submit",
        json={"hf_connection_id": hf_id, "wandb_connection_id": wandb_id},
    )
    assert submitted.status_code == 201, submitted.text
    jobs = submitted.json()
    assert len(jobs) == 2
    assert {job["suite_case_key"] for job in jobs} == {"case_a", "case_b"}
    assert all(job["actual_cost_usd"] is None for job in jobs)
    assert all(job["cost_source"] == "hardware_estimate" for job in jobs)
    assert {job["case_parameters"]["learning_rate"] for job in jobs} == {0.1, 0.2}

    model_volume = fake_hf.payloads[0]["volumes"][0]
    assert model_volume["revision"] == "model-resolved-sha"
    output_volume = fake_hf.payloads[0]["volumes"][1]
    assert output_volume["path"].startswith("sweeps/control-center-runs/")
    assert output_volume["read_only"] is False

    # Repeated submission is idempotent and does not create duplicate jobs.
    repeated = await client.post(
        f"/api/v1/experiment-suites/{suite_artifact['id']}/submit",
        json={"hf_connection_id": hf_id, "wandb_connection_id": wandb_id},
    )
    assert repeated.status_code == 201, repeated.text
    assert [job["id"] for job in repeated.json()] == [job["id"] for job in jobs]
    assert len(fake_hf.payloads) == 2

    for index, job in enumerate(jobs):
        fake_wandb.accuracy_by_run[job["wandb_run_id"]] = 0.8 + index * 0.1
        synced = await client.post(f"/api/v1/external-jobs/{job['id']}/sync")
        assert synced.status_code == 200, synced.text
        assert synced.json()["actual_cost_usd"] is None
        assert synced.json()["provider_url"].endswith(job["external_id"])

    async with session_factory() as session:
        result_count = await session.scalar(
            select(func.count())
            .select_from(Artifact)
            .where(
                Artifact.kind == "experiment_result",
                Artifact.external_job_id.in_([uuid.UUID(job["id"]) for job in jobs]),
            )
        )
        assert result_count == 2

    comparison_response = await client.get(
        f"/api/v1/experiment-suites/{suite_artifact['id']}/comparison"
    )
    assert comparison_response.status_code == 200, comparison_response.text
    comparison = comparison_response.json()
    assert comparison["metric_key"] == "accuracy"
    assert comparison["suite"]["approval"]["decision"] == "approved"
    assert comparison["best_job_id"] == jobs[1]["id"]
    assert comparison["totals"]["completed"] == 2
    assert comparison["totals"]["estimated_cost_usd"] == pytest.approx(0.02)
    assert comparison["totals"]["actual_cost_usd"] is None

    deliverable = (
        await client.post(
            f"/api/v1/projects/{project['id']}/deliverables",
            json={"title": "Best trained model"},
        )
    ).json()
    promoted = await client.post(
        f"/api/v1/experiment-suites/{suite_artifact['id']}/promote",
        json={
            "job_id": jobs[1]["id"],
            "deliverable_id": deliverable["id"],
            "note": "Highest held-out accuracy",
        },
    )
    assert promoted.status_code == 201, promoted.text
    promoted_artifact = promoted.json()
    assert promoted_artifact["deliverable_id"] == deliverable["id"]
    assert promoted_artifact["external_job_id"] == jobs[1]["id"]
    assert promoted_artifact["artifact_metadata"]["suite_case_key"] == "case_b"
    assert promoted_artifact["artifact_metadata"]["approval"]["decision"] == "approved"
    assert (
        promoted_artifact["artifact_metadata"]["volumes"][0]["resolved_revision"]
        == "model-resolved-sha"
    )

    repeated_promotion = await client.post(
        f"/api/v1/experiment-suites/{suite_artifact['id']}/promote",
        json={
            "job_id": jobs[1]["id"],
            "deliverable_id": deliverable["id"],
            "note": "Duplicate click",
        },
    )
    assert repeated_promotion.status_code == 201, repeated_promotion.text
    assert repeated_promotion.json()["id"] == promoted_artifact["id"]

    deliverable_artifacts = await client.get(f"/api/v1/deliverables/{deliverable['id']}/artifacts")
    assert deliverable_artifacts.status_code == 200
    assert len(deliverable_artifacts.json()) == 1

    async with session_factory() as session:
        event = await session.scalar(
            select(ActivityEvent).where(ActivityEvent.event_type == "experiment.result_promoted")
        )
        assert event is not None
        assert event.payload["suite_case_key"] == "case_b"
        job_count = await session.scalar(select(func.count()).select_from(ExternalJob))
        assert job_count == 2


@pytest.mark.asyncio
async def test_experiment_suite_budget_blocks_all_submissions(
    client, session_factory, monkeypatch
) -> None:
    _, issue = await _project_issue(client, "SBD")
    hf_id, wandb_id = await _connections(client)
    fake_hf = FakeHF()
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    monkeypatch.setattr(
        "control_center.experiments.suites.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    created = (
        await client.post(
            "/api/v1/experiment-suites",
            json={
                "issue_id": issue["id"],
                "name": "Experiment suite: Over budget",
                "spec": _suite_spec(max_total_cost_usd=0.005),
            },
        )
    ).json()
    approved = await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text
    submitted = await client.post(
        f"/api/v1/experiment-suites/{created['id']}/submit",
        json={"hf_connection_id": hf_id, "wandb_connection_id": wandb_id},
    )
    assert submitted.status_code == 409
    assert "exceeds approved budget" in submitted.json()["detail"]
    assert fake_hf.payloads == []
    async with session_factory() as session:
        job_count = await session.scalar(select(func.count()).select_from(ExternalJob))
        assert job_count == 0


@pytest.mark.asyncio
async def test_experiment_suite_retries_only_failed_cases(
    client, session_factory, monkeypatch
) -> None:
    _, issue = await _project_issue(client, "SRT")
    hf_id, wandb_id = await _connections(client)
    fake_hf = FakeHF()
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    monkeypatch.setattr(
        "control_center.experiments.suites.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    created = (
        await client.post(
            "/api/v1/experiment-suites",
            json={
                "issue_id": issue["id"],
                "name": "Experiment suite: Retry",
                "spec": _suite_spec(),
            },
        )
    ).json()
    approved = await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text
    first = (
        await client.post(
            f"/api/v1/experiment-suites/{created['id']}/submit",
            json={"hf_connection_id": hf_id, "wandb_connection_id": wandb_id},
        )
    ).json()
    failed_job_id = uuid.UUID(first[0]["id"])
    async with session_factory() as session:
        failed = await session.get(ExternalJob, failed_job_id)
        assert failed is not None
        failed.status = "ERROR"
        failed.error = "Synthetic failure"
        await session.commit()

    retried_response = await client.post(
        f"/api/v1/experiment-suites/{created['id']}/submit",
        json={
            "hf_connection_id": hf_id,
            "wandb_connection_id": wandb_id,
            "retry_failed": True,
        },
    )
    assert retried_response.status_code == 201, retried_response.text
    retried = retried_response.json()
    assert len(retried) == 2
    assert retried[0]["id"] != first[0]["id"]
    assert retried[1]["id"] == first[1]["id"]
    assert len(fake_hf.payloads) == 3
    async with session_factory() as session:
        job_count = await session.scalar(select(func.count()).select_from(ExternalJob))
        assert job_count == 3


@pytest.mark.asyncio
async def test_suite_revision_creates_a_new_job_cohort(
    client, session_factory, monkeypatch
) -> None:
    _, issue = await _project_issue(client, "SREV")
    hf_id, wandb_id = await _connections(client)
    fake_hf = FakeHF()
    monkeypatch.setattr(
        "control_center.experiments.service.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    monkeypatch.setattr(
        "control_center.experiments.suites.hf_jobs_connector_for",
        lambda _connection: fake_hf,
    )
    created = (
        await client.post(
            "/api/v1/experiment-suites",
            json={
                "issue_id": issue["id"],
                "name": "Experiment suite: Versions",
                "spec": _suite_spec(),
            },
        )
    ).json()
    first_approval = await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve"},
    )
    assert first_approval.status_code == 200, first_approval.text
    first = (
        await client.post(
            f"/api/v1/experiment-suites/{created['id']}/submit",
            json={"hf_connection_id": hf_id, "wandb_connection_id": wandb_id},
        )
    ).json()
    assert len(first) == 2

    revised_spec = _suite_spec()
    revised_spec["cases"][0]["env"]["LEARNING_RATE"] = "0.3"
    updated = await client.patch(
        f"/api/v1/artifacts/{created['id']}",
        json={"content": json.dumps(revised_spec)},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["approval_status"] == "draft"
    second_approval = await client.post(
        f"/api/v1/artifacts/{created['id']}/decision",
        json={"decision": "approve"},
    )
    assert second_approval.status_code == 200, second_approval.text
    assert len(second_approval.json()["artifact_metadata"]["approval_history"]) == 2
    second = (
        await client.post(
            f"/api/v1/experiment-suites/{created['id']}/submit",
            json={"hf_connection_id": hf_id, "wandb_connection_id": wandb_id},
        )
    ).json()
    assert len(second) == 2
    assert {job["id"] for job in first}.isdisjoint({job["id"] for job in second})
    assert all(job["suite_spec_hash"] for job in second)

    comparison = (await client.get(f"/api/v1/experiment-suites/{created['id']}/comparison")).json()
    assert {job["job_id"] for job in comparison["jobs"]} == {job["id"] for job in second}
    async with session_factory() as session:
        job_count = await session.scalar(select(func.count()).select_from(ExternalJob))
        assert job_count == 4


@pytest.mark.asyncio
async def test_hf_connector_builds_typed_volumes() -> None:
    from huggingface_hub import Volume

    from control_center.experiments.connectors import HuggingFaceJobsConnector

    captured: dict = {}

    class FakeApi:
        def run_job(self, **kwargs):
            captured.update(kwargs)
            return {"id": "hf-job", "status": {"stage": "SCHEDULING"}}

    connector = HuggingFaceJobsConnector(token="token", namespace="team")
    connector._api = lambda: FakeApi()  # type: ignore[method-assign]
    await connector.submit_job(
        {
            "image": "python:3.12",
            "command": ["python", "train.py"],
            "flavor": "cpu-basic",
            "timeout": 60,
            "volumes": [
                {
                    "type": "model",
                    "source": "team/model",
                    "mount_path": "/models/base",
                    "revision": "resolved-sha",
                    "read_only": True,
                },
                {
                    "type": "bucket",
                    "source": "team/results",
                    "mount_path": "/output",
                    "path": "control-center-runs/job",
                    "read_only": False,
                },
            ],
        }
    )
    volumes = captured["volumes"]
    assert all(isinstance(volume, Volume) for volume in volumes)
    assert volumes[0].revision == "resolved-sha"
    assert volumes[0].read_only is True
    assert volumes[1].path == "control-center-runs/job"
    assert volumes[1].read_only is False


@pytest.mark.asyncio
async def test_experiment_volume_mount_validation() -> None:
    from control_center.experiments.spec import parse_experiment_spec

    spec = _suite_spec()["experiment"]
    spec["volumes"] = [
        {
            "type": "dataset",
            "source": "team/data",
            "mount_path": "/workspace/data",
        }
    ]
    with pytest.raises(ValueError, match="cannot overlap"):
        parse_experiment_spec(spec)

    spec["volumes"] = [
        {
            "type": "model",
            "source": "team/model",
            "mode": "output",
            "mount_path": "/models/output",
        }
    ]
    with pytest.raises(ValueError, match="Only bucket volumes"):
        parse_experiment_spec(spec)
