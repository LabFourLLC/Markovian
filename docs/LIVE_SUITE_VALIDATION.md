# Live experiment-suite validation

This runbook exercises the provider-backed path that deterministic tests cannot prove:

- approval resolves a model revision to an immutable commit;
- one approved suite submits two distinct HF Jobs;
- repeated submission does not duplicate provider jobs;
- each case writes to its own bucket-output prefix;
- W&B metrics and provider job state reconcile into the control center;
- comparison selects the higher-scoring case;
- promotion preserves job, approval, metric, and volume provenance.

The harness is intentionally **manual and double-gated**. It creates a project, issue, deliverable, and two real HF Jobs. Provider charges may apply. It does not use or print the HF/W&B credentials stored by the application.

## Prerequisites

Use disposable or dedicated validation resources:

1. A running control-center stack and an owner/admin session.
2. An active Hugging Face Jobs connection whose namespace can run Jobs and read the validation model/bucket.
3. An active W&B connection whose entity can create runs in the validation project.
4. A readable model repository, for example a small test model. The harness only checks that it is mounted; it does not load the model.
5. A writable HF bucket in `namespace/bucket` form. The harness writes one small `metrics.json` per case.
6. A positive suite budget appropriate for two `cpu-basic` jobs.

Get the connection IDs from **Settings → Integrations** or:

```bash
curl -s --cookie "cc_session=$CONTROL_CENTER_SESSION_TOKEN" \
  http://127.0.0.1:18000/api/v1/integrations
```

The browser session cookie is named `cc_session` by default. Copy only its value into `CONTROL_CENTER_SESSION_TOKEN`; do not put HF or W&B tokens in the shell environment.

## Run

From `apps/api`:

```bash
cd apps/api

export CONTROL_CENTER_API_URL=http://127.0.0.1:18000
read -rsp "Control Center session token: " CONTROL_CENTER_SESSION_TOKEN
export CONTROL_CENTER_SESSION_TOKEN
echo

export HF_CONNECTION_ID="<huggingface connection UUID>"
export WANDB_CONNECTION_ID="<wandb connection UUID>"
export HF_SMOKE_MODEL_REPO="<namespace/model>"
export HF_SMOKE_MODEL_REVISION="main"
export HF_SMOKE_BUCKET="<namespace/bucket>"
export HF_SMOKE_BUCKET_PREFIX="control-center-smoke"
export HF_SMOKE_WANDB_PROJECT="control-center-smoke"
# Optional when the W&B connection has no default entity:
export HF_SMOKE_WANDB_ENTITY="<wandb entity>"

# Budget and timeout controls.
export LIVE_SUITE_CASE_BUDGET_USD=0.50
export LIVE_SUITE_MAX_TOTAL_COST_USD=1.00
export LIVE_SUITE_JOB_TIMEOUT=300
export LIVE_SUITE_POLL_TIMEOUT=1200

# Both gates are required. The second confirms acceptance of provider charges.
export LIVE_SUITE_SMOKE=1
export LIVE_SUITE_ALLOW_CHARGES=yes

uv run python -m control_center.scripts.experiment_suite_smoke
```

Or, from the repository root with the same environment, use `make suite-smoke`.

By default, evidence is written to `live-suite-evidence-<timestamp>.json` in the current directory. Set `LIVE_SUITE_EVIDENCE=/path/to/file.json`, or `LIVE_SUITE_EVIDENCE=-` for stdout.

## Expected evidence

The final JSON must contain `"status": "passed"` and these checks:

- `immutable_provenance_and_approval`
- `two_distinct_jobs_submitted`
- `repeat_submission_is_idempotent`
- `jobs_completed`
- `wandb_metrics_reconciled`
- `bucket_outputs_indexed`
- `comparison_selected_candidate`
- `promotion_provenance_and_idempotency`

The evidence includes the created project/issue/deliverable IDs, suite ID, resolved model revision, provider job IDs, W&B URLs, metric comparison, and promoted artifact. It intentionally excludes the session token and provider credentials.

On failure, the harness writes the evidence collected so far and attempts to cancel non-terminal jobs. Set `LIVE_SUITE_CANCEL_ON_FAILURE=0` only when you deliberately want to inspect or cancel jobs yourself.

If a provider accepts a job but the submission response is lost, the control-center row can have an empty provider ID. The harness cannot cancel that ambiguous job. Check the HF Jobs console for the label `control_center_job_id=<job UUID>` from the evidence and cancel any orphaned job manually before retrying.

## Manual retry-accounting check

The automated suite tests cover retry behavior. To validate provider-side retry accounting as part of deployment acceptance:

1. Add a third disposable case whose command exits non-zero, while leaving the two successful cases unchanged.
2. Approve and submit the suite.
3. Confirm the two successful cases complete and the third is `ERROR`.
4. Call suite submission with `retry_failed: true`.
5. Verify the successful cases keep their original job IDs, only the failed case receives a new job, and the aggregate estimated spend still includes all attempts.

A permanently failing command should fail again on retry; this check is for accounting and idempotency, not recovery. A recoverable live retry requires an external failure gate that is cleared between attempts.

## Billing reconciliation status

The installed Hugging Face Hub SDK exposes job inspection, hardware pricing, logs, and metrics, but no supported job-billing/invoice API. The control center therefore does **not** infer `actual_cost_usd` from hardware estimates. Actual cost remains `null` until a supported billing source is available. This is an explicit limitation, not a failed smoke check.

## After a successful run

1. Attach the evidence file to the deployment/acceptance record.
2. Update `PLAN.md`, `README.md`, and `CHANGELOG.md` with the validation date and disposable resource scope.
3. Confirm the two output prefixes are distinct and contain only the expected files.
4. Remove disposable provider resources when they are no longer needed; retain the control-center audit records.