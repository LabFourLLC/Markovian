from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest

from control_center.experiments.spec import parse_experiment_suite
from control_center.scripts.experiment_suite_smoke import (
    SmokeConfig,
    SmokeFailure,
    build_suite_spec,
    require_live_gate,
    run_smoke,
    validate_approved_suite,
    validate_completion,
    validate_submission,
)


def _config(tmp_path: Path, **overrides) -> SmokeConfig:
    values = {
        "api_url": "http://127.0.0.1:18000",
        "session_token": "session-secret",
        "hf_connection_id": str(uuid.uuid4()),
        "wandb_connection_id": str(uuid.uuid4()),
        "model_repo": "team/tiny-model",
        "model_revision": "main",
        "bucket": "team/results",
        "bucket_prefix": "smoke",
        "wandb_entity": "team",
        "wandb_project": "suite-smoke",
        "timeout_seconds": 300,
        "poll_timeout_seconds": 1200,
        "poll_interval_seconds": 2.0,
        "max_case_cost_usd": 0.5,
        "max_total_cost_usd": 1.0,
        "evidence_path": tmp_path / "evidence.json",
    }
    values.update(overrides)
    return SmokeConfig(**values)


def test_live_smoke_requires_two_explicit_gates(monkeypatch) -> None:
    monkeypatch.delenv("LIVE_SUITE_SMOKE", raising=False)
    monkeypatch.delenv("LIVE_SUITE_ALLOW_CHARGES", raising=False)
    with pytest.raises(SystemExit, match="Refusing to submit provider jobs"):
        require_live_gate()

    monkeypatch.setenv("LIVE_SUITE_SMOKE", "1")
    with pytest.raises(SystemExit, match="Refusing to submit paid HF Jobs"):
        require_live_gate()

    monkeypatch.setenv("LIVE_SUITE_ALLOW_CHARGES", "yes")
    require_live_gate()


def test_live_smoke_refuses_to_disable_budget_guards(monkeypatch) -> None:
    for name in (
        "HF_CONNECTION_ID",
        "WANDB_CONNECTION_ID",
        "HF_SMOKE_MODEL_REPO",
        "HF_SMOKE_BUCKET",
    ):
        monkeypatch.setenv(name, "configured")
    monkeypatch.setenv("LIVE_SUITE_MAX_TOTAL_COST_USD", "0")
    with pytest.raises(ValueError, match="budgets must be positive"):
        SmokeConfig.from_env()


def test_live_smoke_builds_valid_deterministic_two_case_suite(tmp_path: Path) -> None:
    config = _config(tmp_path)
    payload = build_suite_spec(config, name="Live validation")
    suite = parse_experiment_suite(payload)

    assert [case.key for case in suite.cases] == ["baseline", "candidate"]
    assert suite.budget.max_jobs == 2
    assert suite.budget.max_total_cost_usd == 1.0
    assert suite.comparison.metric_key == "smoke_score"
    assert suite.experiment.volumes[0].resolved_revision == ""
    assert suite.experiment.volumes[1].mode == "output"
    assert suite.experiment.volumes[1].read_only is False
    assert "CONTROL_CENTER_PARAMETERS" in (suite.experiment.source.script or "")
    assert config.session_token not in json.dumps(payload)


def test_live_smoke_validates_immutable_approval(tmp_path: Path) -> None:
    config = _config(tmp_path)
    suite = build_suite_spec(config, name="Live validation")
    suite["experiment"]["volumes"][0]["resolved_revision"] = "a" * 40
    artifact = {
        "content": json.dumps(suite),
        "artifact_metadata": {
            "spec_hash": "suite-hash",
            "approval_history": [{"decision": "approved"}],
        },
    }
    result = validate_approved_suite(artifact, config.model_repo)
    assert result == {
        "spec_hash": "suite-hash",
        "model_resolved_revision": "a" * 40,
    }

    suite["experiment"]["volumes"][0]["resolved_revision"] = ""
    artifact["content"] = json.dumps(suite)
    with pytest.raises(SmokeFailure, match="not resolved"):
        validate_approved_suite(artifact, config.model_repo)


def _submitted_job(case_key: str, index: int, suite_hash: str = "suite-hash") -> dict:
    return {
        "id": str(uuid.uuid4()),
        "suite_case_key": case_key,
        "suite_spec_hash": suite_hash,
        "external_id": f"hf-job-{index}",
        "wandb_run_id": f"wandb-run-{index}",
        "status": "SCHEDULING",
    }


def test_live_smoke_requires_distinct_jobs_for_both_cases() -> None:
    jobs = [_submitted_job("baseline", 1), _submitted_job("candidate", 2)]
    validate_submission(jobs, "suite-hash")

    duplicate_provider_id = [jobs[0], {**jobs[1], "external_id": "hf-job-1"}]
    with pytest.raises(SmokeFailure, match="missing or not distinct"):
        validate_submission(duplicate_provider_id, "suite-hash")


def test_live_smoke_completion_requires_metrics_outputs_and_best_case() -> None:
    baseline = _submitted_job("baseline", 1)
    candidate = _submitted_job("candidate", 2)
    for job, score in ((baseline, 0.8), (candidate, 0.9)):
        job.update(
            {
                "status": "COMPLETED",
                "metrics": {"wandb": {"smoke_score": score}},
                "output_artifacts": [{"files": [{"path": f"smoke/run/{job['id']}/metrics.json"}]}],
            }
        )
    comparison = {"best_job_id": candidate["id"]}
    result = validate_completion([baseline, candidate], comparison)
    assert result["best_case"] == "candidate"
    assert result["scores"] == {"baseline": 0.8, "candidate": 0.9}

    candidate["metrics"] = {}
    with pytest.raises(SmokeFailure, match="W&B smoke_score is missing"):
        validate_completion([baseline, candidate], comparison)

    candidate["metrics"] = {"wandb": {"smoke_score": 0.9}}
    candidate["output_artifacts"] = []
    with pytest.raises(SmokeFailure, match="Bucket metrics.json"):
        validate_completion([baseline, candidate], comparison)


@pytest.mark.asyncio
async def test_live_smoke_orchestration_against_mock_control_center(
    tmp_path: Path,
) -> None:
    project_id = str(uuid.uuid4())
    issue_id = str(uuid.uuid4())
    deliverable_id = str(uuid.uuid4())
    suite_id = str(uuid.uuid4())
    promoted_id = str(uuid.uuid4())
    model_sha = "b" * 40
    state: dict = {"submit_calls": 0, "jobs": [], "promoted": None}

    def response(status: int, payload) -> httpx.Response:
        return httpx.Response(status, json=payload)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        payload = json.loads(request.content or b"{}")
        if request.method == "GET" and path == "/api/v1/ready":
            return response(200, {"status": "ready"})
        if request.method == "POST" and path == "/api/v1/projects":
            return response(201, {"id": project_id})
        if request.method == "POST" and path == f"/api/v1/projects/{project_id}/issues":
            return response(201, {"id": issue_id})
        if request.method == "POST" and path == f"/api/v1/projects/{project_id}/deliverables":
            return response(201, {"id": deliverable_id})
        if request.method == "POST" and path == "/api/v1/experiment-suites":
            state["suite_spec"] = payload["spec"]
            return response(
                201,
                {
                    "id": suite_id,
                    "content": json.dumps(payload["spec"]),
                    "artifact_metadata": {},
                },
            )
        if request.method == "POST" and path == f"/api/v1/artifacts/{suite_id}/decision":
            approved = json.loads(json.dumps(state["suite_spec"]))
            approved["experiment"]["volumes"][0]["resolved_revision"] = model_sha
            state["approved"] = approved
            return response(
                200,
                {
                    "id": suite_id,
                    "content": json.dumps(approved),
                    "artifact_metadata": {
                        "spec_hash": "suite-hash",
                        "approval_history": [{"decision": "approved", "spec_hash": "suite-hash"}],
                    },
                },
            )
        if request.method == "POST" and path == f"/api/v1/experiment-suites/{suite_id}/submit":
            state["submit_calls"] += 1
            if not state["jobs"]:
                for index, case in enumerate(("baseline", "candidate"), start=1):
                    state["jobs"].append(
                        {
                            "id": str(uuid.uuid4()),
                            "suite_case_key": case,
                            "suite_spec_hash": "suite-hash",
                            "external_id": f"hf-job-{index}",
                            "wandb_run_id": f"wandb-run-{index}",
                            "status": "SCHEDULING",
                        }
                    )
            return response(201, state["jobs"])
        if request.method == "POST" and path.startswith("/api/v1/external-jobs/"):
            job_id = path.split("/")[4]
            job = next(item for item in state["jobs"] if item["id"] == job_id)
            score = 0.8 if job["suite_case_key"] == "baseline" else 0.9
            job.update(
                {
                    "status": "COMPLETED",
                    "metrics": {"wandb": {"smoke_score": score}},
                    "output_artifacts": [{"files": [{"path": f"smoke/{job_id}/metrics.json"}]}],
                }
            )
            return response(200, job)
        if request.method == "GET" and path == f"/api/v1/experiment-suites/{suite_id}/comparison":
            return response(
                200,
                {
                    "best_job_id": state["jobs"][1]["id"],
                    "jobs": state["jobs"],
                },
            )
        if request.method == "POST" and path == f"/api/v1/experiment-suites/{suite_id}/promote":
            if state["promoted"] is None:
                best = state["jobs"][1]
                state["promoted"] = {
                    "id": promoted_id,
                    "external_job_id": best["id"],
                    "artifact_metadata": {
                        "suite_case_key": "candidate",
                        "provider_job_id": best["external_id"],
                        "approval": {"spec_hash": "suite-hash"},
                        "volumes": [{"resolved_revision": model_sha}],
                    },
                }
            return response(201, state["promoted"])
        if request.method == "GET" and path == f"/api/v1/deliverables/{deliverable_id}/artifacts":
            return response(200, [state["promoted"]])
        raise AssertionError(f"Unexpected request: {request.method} {path}")

    config = _config(tmp_path)
    transport = httpx.MockTransport(handler)
    evidence = await run_smoke(config, transport=transport)

    assert evidence["status"] == "passed"
    assert state["submit_calls"] == 2
    assert evidence["approval"]["model_resolved_revision"] == model_sha
    assert evidence["comparison_check"]["best_case"] == "candidate"
    assert evidence["promoted_artifact"]["id"] == promoted_id
    assert "promotion_provenance_and_idempotency" in evidence["checks"]
    evidence_json = config.evidence_path.read_text()
    assert json.loads(evidence_json)["status"] == "passed"
    assert config.session_token not in evidence_json
