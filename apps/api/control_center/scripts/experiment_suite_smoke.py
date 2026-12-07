from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

TERMINAL_JOB_STATES = {"COMPLETED", "ERROR", "CANCELED", "DELETED"}


class SmokeFailure(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class SmokeConfig:
    api_url: str
    session_token: str
    hf_connection_id: str
    wandb_connection_id: str
    model_repo: str
    model_revision: str
    bucket: str
    bucket_prefix: str
    wandb_entity: str
    wandb_project: str
    timeout_seconds: int
    poll_timeout_seconds: int
    poll_interval_seconds: float
    max_case_cost_usd: float
    max_total_cost_usd: float
    evidence_path: Path
    cookie_name: str = "cc_session"
    cancel_on_failure: bool = True

    @classmethod
    def from_env(cls) -> SmokeConfig:
        required = {
            "HF_CONNECTION_ID": os.environ.get("HF_CONNECTION_ID", ""),
            "WANDB_CONNECTION_ID": os.environ.get("WANDB_CONNECTION_ID", ""),
            "HF_SMOKE_MODEL_REPO": os.environ.get("HF_SMOKE_MODEL_REPO", ""),
            "HF_SMOKE_BUCKET": os.environ.get("HF_SMOKE_BUCKET", ""),
        }
        missing = [name for name, value in required.items() if not value.strip()]
        if missing:
            raise ValueError(f"Missing required environment variables: {', '.join(missing)}")
        max_case_cost_usd = float(os.environ.get("LIVE_SUITE_CASE_BUDGET_USD", "0.50"))
        max_total_cost_usd = float(os.environ.get("LIVE_SUITE_MAX_TOTAL_COST_USD", "1.00"))
        if max_case_cost_usd <= 0 or max_total_cost_usd <= 0:
            raise ValueError(
                "Live suite budgets must be positive; zero would disable the budget guard"
            )
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        return cls(
            api_url=os.environ.get("CONTROL_CENTER_API_URL", "http://127.0.0.1:18000").rstrip("/"),
            session_token=os.environ.get("CONTROL_CENTER_SESSION_TOKEN", ""),
            hf_connection_id=required["HF_CONNECTION_ID"].strip(),
            wandb_connection_id=required["WANDB_CONNECTION_ID"].strip(),
            model_repo=required["HF_SMOKE_MODEL_REPO"].strip(),
            model_revision=os.environ.get("HF_SMOKE_MODEL_REVISION", "main").strip() or "main",
            bucket=required["HF_SMOKE_BUCKET"].strip(),
            bucket_prefix=os.environ.get("HF_SMOKE_BUCKET_PREFIX", "control-center-smoke").strip(),
            wandb_entity=os.environ.get("HF_SMOKE_WANDB_ENTITY", "").strip(),
            wandb_project=os.environ.get("HF_SMOKE_WANDB_PROJECT", "control-center-smoke").strip(),
            timeout_seconds=max(60, int(os.environ.get("LIVE_SUITE_JOB_TIMEOUT", "300"))),
            poll_timeout_seconds=max(60, int(os.environ.get("LIVE_SUITE_POLL_TIMEOUT", "1200"))),
            poll_interval_seconds=max(2.0, float(os.environ.get("LIVE_SUITE_POLL_INTERVAL", "15"))),
            max_case_cost_usd=max_case_cost_usd,
            max_total_cost_usd=max_total_cost_usd,
            evidence_path=Path(
                os.environ.get(
                    "LIVE_SUITE_EVIDENCE",
                    f"live-suite-evidence-{stamp}.json",
                )
            ),
            cookie_name=os.environ.get("SESSION_COOKIE_NAME", "cc_session"),
            cancel_on_failure=os.environ.get("LIVE_SUITE_CANCEL_ON_FAILURE", "1") != "0",
        )

    def public_dict(self) -> dict[str, Any]:
        return {
            "api_url": self.api_url,
            "hf_connection_id": self.hf_connection_id,
            "wandb_connection_id": self.wandb_connection_id,
            "model_repo": self.model_repo,
            "model_revision": self.model_revision,
            "bucket": self.bucket,
            "bucket_prefix": self.bucket_prefix,
            "wandb_entity": self.wandb_entity,
            "wandb_project": self.wandb_project,
            "timeout_seconds": self.timeout_seconds,
            "poll_timeout_seconds": self.poll_timeout_seconds,
            "max_case_cost_usd": self.max_case_cost_usd,
            "max_total_cost_usd": self.max_total_cost_usd,
            "cancel_on_failure": self.cancel_on_failure,
        }


def require_live_gate() -> None:
    if os.environ.get("LIVE_SUITE_SMOKE") != "1":
        raise SystemExit(
            "Refusing to submit provider jobs. Set LIVE_SUITE_SMOKE=1 after "
            "reviewing docs/LIVE_SUITE_VALIDATION.md."
        )
    if os.environ.get("LIVE_SUITE_ALLOW_CHARGES") != "yes":
        raise SystemExit(
            "Refusing to submit paid HF Jobs. Set LIVE_SUITE_ALLOW_CHARGES=yes "
            "to confirm that you accept provider charges."
        )


def build_suite_spec(config: SmokeConfig, *, name: str) -> dict[str, Any]:
    script = """import json
import os
from pathlib import Path

parameters = json.loads(os.environ.get("CONTROL_CENTER_PARAMETERS", "{}"))
score = float(parameters["score"])
case_key = os.environ["CONTROL_CENTER_CASE_KEY"]
if not Path("/models/base").exists():
    raise RuntimeError("The approved model volume was not mounted")

import wandb

run = wandb.init()
wandb.log({"smoke_score": score})
run.summary["smoke_score"] = score
run.finish()

output_dir = Path(os.environ.get("SMOKE_OUTPUT_DIR", "/output"))
output_dir.mkdir(parents=True, exist_ok=True)
(output_dir / "metrics.json").write_text(
    json.dumps({"case": case_key, "smoke_score": score}) + "\\n"
)
print(json.dumps({"case": case_key, "smoke_score": score}))
"""
    return {
        "name": name,
        "description": "Live two-case validation of suite approval and provenance.",
        "experiment": {
            "name": "Live suite smoke",
            "description": "Deterministic W&B metric and bucket output.",
            "source": {
                "type": "inline",
                "repository_id": None,
                "ref": "main",
                "script_path": "train.py",
                "working_directory": "",
                "command": [
                    "bash",
                    "-lc",
                    "python -m pip install --quiet wandb && python train.py",
                ],
                "script": script,
                "commit": False,
                "branch": None,
                "base_branch": "main",
                "open_pull_request": False,
            },
            "runtime": {
                "image": "python:3.12",
                "flavor": "cpu-basic",
                "timeout_seconds": config.timeout_seconds,
                "env": {
                    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                    "SMOKE_OUTPUT_DIR": "/output",
                },
                "needs_hf_token": False,
            },
            "volumes": [
                {
                    "type": "model",
                    "source": config.model_repo,
                    "mode": "input",
                    "revision": config.model_revision,
                    "mount_path": "/models/base",
                },
                {
                    "type": "bucket",
                    "source": config.bucket,
                    "mode": "output",
                    "mount_path": "/output",
                    "path": config.bucket_prefix,
                    "read_only": False,
                },
            ],
            "tracking": {
                "enabled": True,
                "entity": config.wandb_entity,
                "project": config.wandb_project,
                "run_name": "",
                "group": name,
                "tags": ["control-center-live-smoke"],
            },
            "budget": {"max_cost_usd": config.max_case_cost_usd},
        },
        "cases": [
            {
                "key": "baseline",
                "name": "Baseline",
                "parameters": {"score": 0.8},
                "env": {"SMOKE_CASE": "baseline"},
            },
            {
                "key": "candidate",
                "name": "Candidate",
                "parameters": {"score": 0.9},
                "env": {"SMOKE_CASE": "candidate"},
            },
        ],
        "comparison": {"metric_key": "smoke_score", "direction": "maximize"},
        "budget": {
            "max_total_cost_usd": config.max_total_cost_usd,
            "max_jobs": 2,
        },
    }


async def _api_json(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    *,
    expected: tuple[int, ...] = (200,),
    payload: dict[str, Any] | None = None,
) -> Any:
    response = await client.request(method, path, json=payload)
    if response.status_code not in expected:
        raise SmokeFailure(
            f"{method} {path} returned {response.status_code}: {response.text[:1000]}"
        )
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError as exc:
        raise SmokeFailure(f"{method} {path} did not return JSON") from exc


def validate_approved_suite(artifact: dict[str, Any], model_repo: str) -> dict[str, str]:
    content = artifact.get("content")
    suite = json.loads(content) if isinstance(content, str) else content
    if not isinstance(suite, dict):
        raise SmokeFailure("Approved suite content is not a JSON object")
    model_volumes = [
        volume
        for volume in suite.get("experiment", {}).get("volumes", [])
        if volume.get("type") == "model" and volume.get("source") == model_repo
    ]
    if len(model_volumes) != 1:
        raise SmokeFailure("Approved suite does not contain the expected model volume")
    resolved_revision = str(model_volumes[0].get("resolved_revision") or "")
    if not resolved_revision:
        raise SmokeFailure("Model volume revision was not resolved before approval")
    history = artifact.get("artifact_metadata", {}).get("approval_history") or []
    if not history or history[-1].get("decision") != "approved":
        raise SmokeFailure("Approval history does not contain the suite approval")
    spec_hash = str(artifact.get("artifact_metadata", {}).get("spec_hash") or "")
    if not spec_hash:
        raise SmokeFailure("Approved suite has no spec hash")
    return {"spec_hash": spec_hash, "model_resolved_revision": resolved_revision}


def validate_submission(jobs: list[dict[str, Any]], suite_hash: str) -> None:
    if len(jobs) != 2:
        raise SmokeFailure(f"Expected two submitted cases, received {len(jobs)}")
    if {job.get("suite_case_key") for job in jobs} != {"baseline", "candidate"}:
        raise SmokeFailure("Submitted jobs do not match the approved case keys")
    if any(job.get("suite_spec_hash") != suite_hash for job in jobs):
        raise SmokeFailure("Submitted jobs do not share the approved suite spec hash")
    if any(job.get("status") == "ERROR" for job in jobs):
        details = "; ".join(f"{job.get('suite_case_key')}: {job.get('error')}" for job in jobs)
        raise SmokeFailure(f"Provider submission failed: {details}")
    external_ids = [str(job.get("external_id") or "") for job in jobs]
    if not all(external_ids) or len(set(external_ids)) != 2:
        raise SmokeFailure("Provider job IDs are missing or not distinct")
    wandb_ids = [str(job.get("wandb_run_id") or "") for job in jobs]
    if not all(wandb_ids) or len(set(wandb_ids)) != 2:
        raise SmokeFailure("W&B run IDs are missing or not distinct")


def metric_value(job: dict[str, Any], metric_key: str = "smoke_score") -> float | None:
    metrics = job.get("metrics") or {}
    wandb = metrics.get("wandb") if isinstance(metrics.get("wandb"), dict) else {}
    for value in (wandb.get(metric_key), metrics.get(metric_key)):
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, int | float):
            return float(value)
    return None


def has_output_file(job: dict[str, Any], filename: str = "metrics.json") -> bool:
    for output in job.get("output_artifacts") or []:
        for item in output.get("files") or []:
            if str(item.get("path") or "").endswith(filename):
                return True
    return False


def validate_completion(jobs: list[dict[str, Any]], comparison: dict[str, Any]) -> dict[str, Any]:
    incomplete = [
        f"{job.get('suite_case_key')}={job.get('status')}"
        for job in jobs
        if job.get("status") != "COMPLETED"
    ]
    if incomplete:
        raise SmokeFailure(f"Jobs did not complete successfully: {', '.join(incomplete)}")
    missing_metrics = [str(job.get("suite_case_key")) for job in jobs if metric_value(job) is None]
    if missing_metrics:
        raise SmokeFailure(f"W&B smoke_score is missing for cases: {', '.join(missing_metrics)}")
    missing_outputs = [str(job.get("suite_case_key")) for job in jobs if not has_output_file(job)]
    if missing_outputs:
        raise SmokeFailure(
            f"Bucket metrics.json was not indexed for cases: {', '.join(missing_outputs)}"
        )
    best_job_id = str(comparison.get("best_job_id") or "")
    best_job = next((job for job in jobs if str(job.get("id")) == best_job_id), None)
    if best_job is None:
        raise SmokeFailure("Comparison did not identify a best completed job")
    if best_job.get("suite_case_key") != "candidate":
        raise SmokeFailure("Comparison did not select the higher-scoring candidate case")
    return {
        "best_job_id": best_job_id,
        "best_case": "candidate",
        "scores": {str(job.get("suite_case_key")): metric_value(job) for job in jobs},
    }


def _write_evidence(path: Path, evidence: dict[str, Any]) -> None:
    if str(path) == "-":
        print(json.dumps(evidence, indent=2, default=str))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(evidence, indent=2, default=str) + "\n")


async def _cancel_outstanding(client: httpx.AsyncClient, jobs: list[dict[str, Any]]) -> list[str]:
    cancelled: list[str] = []
    for job in jobs:
        if job.get("status") in TERMINAL_JOB_STATES or not job.get("external_id"):
            continue
        try:
            await _api_json(
                client,
                "POST",
                f"/api/v1/external-jobs/{job['id']}/cancel",
            )
            cancelled.append(str(job["id"]))
        except Exception as exc:
            print(f"Failed to cancel job {job.get('id')}: {exc}", file=sys.stderr)
    return cancelled


async def run_smoke(
    config: SmokeConfig,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    run_suffix = uuid.uuid4().hex[:10].upper()
    suite_name = f"Live suite smoke {run_suffix}"
    evidence: dict[str, Any] = {
        "status": "running",
        "started_at": datetime.now(UTC).isoformat(),
        "config": config.public_dict(),
        "checks": [],
    }
    jobs: list[dict[str, Any]] = []
    suite_id = ""
    cookies = {config.cookie_name: config.session_token} if config.session_token else {}
    try:
        async with httpx.AsyncClient(
            base_url=config.api_url,
            cookies=cookies,
            timeout=httpx.Timeout(60, connect=15),
            transport=transport,
        ) as client:
            await _api_json(client, "GET", "/api/v1/ready")
            project = await _api_json(
                client,
                "POST",
                "/api/v1/projects",
                expected=(201,),
                payload={
                    "key": f"LS{run_suffix}",
                    "name": suite_name,
                    "description": "Disposable live experiment-suite validation.",
                },
            )
            issue = await _api_json(
                client,
                "POST",
                f"/api/v1/projects/{project['id']}/issues",
                expected=(201,),
                payload={
                    "title": "Validate live experiment suite",
                    "description": "Created by experiment_suite_smoke.",
                    "priority": "high",
                },
            )
            deliverable = await _api_json(
                client,
                "POST",
                f"/api/v1/projects/{project['id']}/deliverables",
                expected=(201,),
                payload={
                    "title": "Best live smoke result",
                    "acceptance_criteria": "Highest smoke_score with complete provenance.",
                },
            )
            evidence["project_id"] = project["id"]
            evidence["issue_id"] = issue["id"]
            evidence["deliverable_id"] = deliverable["id"]

            suite = await _api_json(
                client,
                "POST",
                "/api/v1/experiment-suites",
                expected=(201,),
                payload={
                    "issue_id": issue["id"],
                    "name": f"Experiment suite: {suite_name}",
                    "spec": build_suite_spec(config, name=suite_name),
                },
            )
            suite_id = str(suite["id"])
            evidence["suite_artifact_id"] = suite_id
            approved = await _api_json(
                client,
                "POST",
                f"/api/v1/artifacts/{suite['id']}/decision",
                payload={
                    "decision": "approve",
                    "note": "Disposable live smoke validation.",
                    "hf_connection_id": config.hf_connection_id,
                },
            )
            provenance = validate_approved_suite(approved, config.model_repo)
            evidence["approval"] = provenance
            evidence["checks"].append("immutable_provenance_and_approval")

            jobs = await _api_json(
                client,
                "POST",
                f"/api/v1/experiment-suites/{suite['id']}/submit",
                expected=(201,),
                payload={
                    "hf_connection_id": config.hf_connection_id,
                    "wandb_connection_id": config.wandb_connection_id,
                    "retry_failed": False,
                },
            )
            validate_submission(jobs, provenance["spec_hash"])
            evidence["checks"].append("two_distinct_jobs_submitted")
            repeated = await _api_json(
                client,
                "POST",
                f"/api/v1/experiment-suites/{suite['id']}/submit",
                expected=(201,),
                payload={
                    "hf_connection_id": config.hf_connection_id,
                    "wandb_connection_id": config.wandb_connection_id,
                    "retry_failed": False,
                },
            )
            if [job["id"] for job in repeated] != [job["id"] for job in jobs]:
                raise SmokeFailure("Repeated suite submission created duplicate jobs")
            if [job.get("external_id") for job in repeated] != [
                job.get("external_id") for job in jobs
            ]:
                raise SmokeFailure("Repeated suite submission changed provider jobs")
            evidence["checks"].append("repeat_submission_is_idempotent")

            deadline = time.monotonic() + config.poll_timeout_seconds
            comparison: dict[str, Any] = {}
            last_wait_reason = "jobs are still running"
            while True:
                refreshed: list[dict[str, Any]] = []
                for job in jobs:
                    try:
                        refreshed.append(
                            await _api_json(
                                client,
                                "POST",
                                f"/api/v1/external-jobs/{job['id']}/sync",
                            )
                        )
                    except SmokeFailure as exc:
                        evidence.setdefault("sync_warnings", []).append(str(exc))
                        refreshed.append(
                            await _api_json(
                                client,
                                "GET",
                                f"/api/v1/external-jobs/{job['id']}",
                            )
                        )
                jobs = refreshed
                evidence["jobs"] = jobs
                statuses = {str(job.get("suite_case_key")): str(job.get("status")) for job in jobs}
                print(f"Job statuses: {statuses}", flush=True)
                if all(job.get("status") in TERMINAL_JOB_STATES for job in jobs):
                    if any(job.get("status") != "COMPLETED" for job in jobs):
                        raise SmokeFailure(f"One or more jobs failed: {statuses}")
                    comparison = await _api_json(
                        client,
                        "GET",
                        f"/api/v1/experiment-suites/{suite['id']}/comparison",
                    )
                    try:
                        evidence["comparison_check"] = validate_completion(jobs, comparison)
                        break
                    except SmokeFailure as exc:
                        last_wait_reason = str(exc)
                if time.monotonic() >= deadline:
                    raise SmokeFailure(
                        f"Timed out waiting for suite validation: {last_wait_reason}"
                    )
                await asyncio.sleep(config.poll_interval_seconds)

            evidence["comparison"] = comparison
            evidence["checks"].extend(
                ["jobs_completed", "wandb_metrics_reconciled", "bucket_outputs_indexed"]
            )
            promoted = await _api_json(
                client,
                "POST",
                f"/api/v1/experiment-suites/{suite['id']}/promote",
                expected=(201,),
                payload={
                    "job_id": comparison["best_job_id"],
                    "deliverable_id": deliverable["id"],
                    "note": "Highest deterministic live-smoke score.",
                },
            )
            metadata = promoted.get("artifact_metadata") or {}
            if metadata.get("suite_case_key") != "candidate":
                raise SmokeFailure("Promoted artifact does not identify the candidate case")
            if metadata.get("provider_job_id") != next(
                job.get("external_id") for job in jobs if job["id"] == comparison["best_job_id"]
            ):
                raise SmokeFailure("Promoted artifact has the wrong provider job provenance")
            approval = metadata.get("approval") or {}
            if approval.get("spec_hash") != provenance["spec_hash"]:
                raise SmokeFailure("Promoted artifact is not bound to the suite approval")
            if not any(
                volume.get("resolved_revision") == provenance["model_resolved_revision"]
                for volume in metadata.get("volumes") or []
            ):
                raise SmokeFailure("Promoted artifact lost the resolved model revision")
            repeated_promotion = await _api_json(
                client,
                "POST",
                f"/api/v1/experiment-suites/{suite['id']}/promote",
                expected=(201,),
                payload={
                    "job_id": comparison["best_job_id"],
                    "deliverable_id": deliverable["id"],
                    "note": "Idempotency check.",
                },
            )
            if repeated_promotion.get("id") != promoted.get("id"):
                raise SmokeFailure("Repeated promotion created a duplicate artifact")
            deliverable_artifacts = await _api_json(
                client,
                "GET",
                f"/api/v1/deliverables/{deliverable['id']}/artifacts",
            )
            if [item.get("id") for item in deliverable_artifacts] != [promoted["id"]]:
                raise SmokeFailure("Deliverable does not contain exactly one promoted result")
            evidence["promoted_artifact"] = promoted
            evidence["checks"].extend(
                ["comparison_selected_candidate", "promotion_provenance_and_idempotency"]
            )
            evidence["status"] = "passed"
            return evidence
    except Exception as exc:
        evidence["status"] = "failed"
        evidence["error"] = str(exc)
        if config.cancel_on_failure:
            cookies = {config.cookie_name: config.session_token} if config.session_token else {}
            async with httpx.AsyncClient(
                base_url=config.api_url,
                cookies=cookies,
                timeout=httpx.Timeout(60, connect=15),
                transport=transport,
            ) as client:
                # A failed/ambiguous submit response may have created jobs
                # before the exception. Recover their IDs from the suite so
                # cleanup does not depend on the response that was lost.
                if suite_id:
                    try:
                        jobs = await _api_json(
                            client,
                            "GET",
                            f"/api/v1/external-jobs?suite_artifact_id={suite_id}",
                        )
                        evidence["jobs"] = jobs
                    except Exception as lookup_exc:
                        evidence["cleanup_lookup_error"] = str(lookup_exc)
                evidence["cancelled_job_ids"] = await _cancel_outstanding(client, jobs)
        raise
    finally:
        evidence["finished_at"] = datetime.now(UTC).isoformat()
        _write_evidence(config.evidence_path, evidence)
        if str(config.evidence_path) != "-":
            stream = sys.stderr if evidence["status"] == "failed" else sys.stdout
            print(f"Evidence written to {config.evidence_path}", file=stream)


async def _async_main() -> dict[str, Any]:
    config = SmokeConfig.from_env()
    return await run_smoke(config)


def main() -> None:
    try:
        require_live_gate()
        evidence = asyncio.run(_async_main())
    except SystemExit:
        raise
    except Exception as exc:
        print(f"Live suite validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(
        json.dumps(
            {
                "status": evidence["status"],
                "suite_artifact_id": evidence.get("suite_artifact_id"),
                "best_job_id": evidence.get("comparison", {}).get("best_job_id"),
                "checks": evidence.get("checks", []),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
