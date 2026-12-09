# API Guide

## Basics

- Base URL: `http://127.0.0.1:18000/api/v1`
- Interactive schema: `http://127.0.0.1:18000/docs`
- OpenAPI document: `http://127.0.0.1:18000/openapi.json`
- Browser requests use the same-origin Next.js `/api/*` rewrite.
- Authenticated requests use the HTTP-only session cookie.

Errors use normal HTTP status codes with a JSON `detail` field where applicable.

## Authentication

| Method | Path | Purpose |
|---|---|---|
| GET | `/auth/config` | Auth mode, enabled methods, setup state |
| POST | `/auth/setup` | One-time first-owner setup |
| POST | `/auth/login` | Local email/password login |
| POST | `/auth/logout` | Revoke current session |
| GET | `/auth/me` | Current user |
| POST | `/auth/change-password` | Change password and revoke other sessions |
| GET | `/auth/oidc/login` | Start OIDC flow |
| GET | `/auth/oidc/callback` | OIDC callback |

Example login:

```bash
curl -c cookies.txt -X POST http://127.0.0.1:18000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"owner@example.com","password":"your-password"}'
```

## Work graph

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/projects` | List/create projects |
| GET/PATCH/DELETE | `/projects/{id}` | Read/update/delete project |
| GET | `/projects/{id}/board` | Board states and issues |
| GET/POST | `/projects/{id}/milestones` | Milestones |
| PATCH | `/projects/{id}/milestones/{milestone_id}` | Edit milestone details/status/date |
| GET/POST | `/projects/{id}/deliverables` | Deliverables |
| PATCH | `/projects/{id}/deliverables/{deliverable_id}` | Edit deliverable details/status/milestone |
| GET/POST | `/projects/{id}/resources` | Linked repositories/resources |
| DELETE | `/projects/{id}/resources/{link_id}` | Unlink resource |
| POST | `/projects/{id}/issues` | Create issue |
| GET/PATCH/DELETE | `/issues/{id}` | Read/update/delete issue |
| GET | `/issues/{id}/artifacts` | Issue artifacts |
| PATCH | `/artifacts/{id}` | Edit implementation plan content |
| POST | `/artifacts/{id}/revisions` | Request a new draft plan version from natural-language feedback |
| POST | `/artifacts/{id}/decision` | Approve/reject an implementation plan or continuation |
| GET | `/issues/{id}/pull-requests` | Normalized PRs linked to an issue |
| GET | `/projects/{id}/pull-requests` | PRs linked to a project |
| GET | `/pull-requests/{id}` | PR state, branches, review and check summary |
| GET | `/pull-requests/{id}/checks` | Synchronized check runs |
| GET | `/pull-requests/{id}/feedback` | Reviews, review comments, and PR comments |
| POST | `/pull-requests/{id}/sync` | Reconcile immediately with the provider |
| POST | `/pull-requests/{id}/continuations` | Create an approval-bound same-branch revision run |

## Agents and runs

| Method | Path | Purpose |
|---|---|---|
| GET | `/agents` | List agent definitions |
| GET | `/agents/{slug}` | Read latest agent definition |
| PUT | `/agents/{slug}/model-profile` | Assign model profile and optional `model_override` |
| POST | `/agent-runs` | Create a run |
| GET | `/agent-runs` | List runs with project/issue/status/mode/agent filters |
| GET | `/agent-runs/page` | Cursor-paginated Run Center feed |
| GET | `/agent-runs/{id}` | Read run |
| POST | `/agent-runs/{id}/cancel` | Request cancellation, revoke capability, stop executor |
| POST | `/agent-runs/{id}/retry` | Create a linked retry; external execution requires approval |
| GET | `/agent-runs/{id}/trace` | Full message trace plus aggregated model reasoning |
| GET | `/agent-runs/{id}/events` | Persisted event list |
| GET | `/agent-runs/{id}/events/stream` | SSE event stream with `Last-Event-ID` replay |
| GET | `/agent-runs/{id}/artifacts` | Run artifacts |
| GET | `/agent-runs/{id}/usage` | Per-LLM-call token/cost usage events |
| GET | `/agent-runs/{id}/tool-invocations` | Tool audit records |
| GET | `/inbox` | Actionable approvals, failures, feedback, and completed work |
| GET | `/proposals` | List proposals, optionally by project/status |
| GET | `/proposals/{id}` | Read proposal |
| POST | `/proposals/{id}/decision` | Approve/reject project changeset |

### Create a planning run

```bash
curl -b cookies.txt -X POST http://127.0.0.1:18000/api/v1/agent-runs \
  -H 'Content-Type: application/json' \
  -d '{
    "agent_slug": "software-engineer",
    "project_id": "PROJECT_UUID",
    "issue_id": "ISSUE_UUID",
    "mode": "plan",
    "prompt": "Inspect the repository and plan this issue."
  }'
```

### Create an approved execution run

```bash
curl -b cookies.txt -X POST http://127.0.0.1:18000/api/v1/agent-runs \
  -H 'Content-Type: application/json' \
  -d '{
    "agent_slug": "software-engineer",
    "project_id": "PROJECT_UUID",
    "issue_id": "ISSUE_UUID",
    "plan_artifact_id": "APPROVED_PLAN_UUID",
    "mode": "execute",
    "prompt": "Execute the approved plan and run tests."
  }'
```

Execution requires an approved implementation-plan artifact. The backend snapshots the approved content, creates the branch, commits, pushes, and idempotently opens the draft PR.

### Revise a plan with feedback

```bash
curl -b cookies.txt -X POST http://127.0.0.1:18000/api/v1/artifacts/PLAN_UUID/revisions \
  -H 'Content-Type: application/json' \
  -d '{"feedback": "Split the migration into its own step and add rollback coverage."}'
```

Feedback is accepted while the plan is `draft` or `rejected`. The endpoint queues a new read-only planning run with the exact plan snapshot and feedback, then saves a new draft artifact linked to the original. Approved plans are stable; use manual edit (which resets approval) to change them.

Run creation accepts an optional budget:

```json
{
  "budget": {
    "max_total_tokens": 250000,
    "max_cost_usd": 2.5
  }
}
```

`0` means unlimited. Cost estimates require input/output rates in configuration. Budget checks occur after provider usage is reported, so they are guardrails rather than pre-authorization limits.

### Create a feedback continuation

```bash
curl -b cookies.txt -X POST \
  http://127.0.0.1:18000/api/v1/pull-requests/PR_UUID/continuations \
  -H 'Content-Type: application/json' \
  -d '{
    "feedback_ids": ["FEEDBACK_UUID"],
    "prompt": "Address the selected review feedback and run tests."
  }'
```

The response contains a `revise` run in `awaiting_approval` and a `continuation_plan` artifact. Approve that artifact through `/artifacts/{id}/decision` to queue the run. The executor fetches the existing PR branch and pushes without force; it never opens a duplicate PR.

## Model providers

| Method | Path | Purpose |
|---|---|---|
| GET | `/model-providers/presets` | Provider presets |
| GET/POST | `/model-profiles` | List/create profiles |
| PATCH/DELETE | `/model-profiles/{id}` | Update/delete profile |
| POST | `/model-profiles/{id}/test` | Sync and discover models |
| POST | `/model-profiles/{id}/sync` | Sync profile to PyAgent |
| POST | `/model-profiles/{id}/default` | Set default |
| PUT | `/agents/{slug}/model-profile` | Assign profile and optional model override to agent |

`PUT /agents/{slug}/model-profile` accepts `{"profile_name": "hf-inference", "model_override": "Qwen/Qwen2.5-Coder-7B-Instruct"}`. `model_override` is optional; when set, the agent uses that model with the assigned profile's provider credentials. Send `null` to clear it.

## Integrations

| Method | Path | Purpose |
|---|---|---|
| GET | `/integrations` | List connections |
| DELETE | `/integrations/{id}` | Delete a GitHub connection and its local repository/PR links |
| GET | `/integrations/github/manifest` | Create GitHub App manifest |
| GET | `/integrations/github/manifest/callback` | Manifest conversion callback |
| GET | `/integrations/github/setup` | Installation callback |
| POST | `/integrations/github/webhook` | Signed webhook ingestion |
| GET | `/integrations/{id}/repositories` | Discover/sync repositories |

## Experiments and external jobs

| Method | Path | Purpose |
|---|---|---|
| POST | `/integrations/huggingface` | Create encrypted HF Jobs connection |
| POST | `/integrations/wandb` | Create encrypted W&B connection |
| POST | `/integrations/{id}/test` | Validate provider credentials |
| GET | `/integrations/{id}/hf-hardware` | List HF Jobs hardware/prices |
| GET | `/integrations/{id}/wandb/runs` | Query W&B runs |
| POST | `/experiment-specs` | Create a draft experiment specification |
| GET | `/experiment-specs/{id}` | Read an experiment specification |
| POST | `/experiment-suites` | Create a draft multi-case experiment suite |
| GET | `/experiment-suites` | List suites by issue |
| GET | `/experiment-suites/{id}` | Read a suite definition |
| POST | `/experiment-suites/{id}/submit` | Submit all missing cases after approval |
| GET | `/experiment-suites/{id}/comparison` | Compare job metrics, costs, and provenance |
| POST | `/experiment-suites/{id}/promote` | Promote a completed result to a deliverable |
| GET | `/deliverables/{id}/artifacts` | List result artifacts promoted to a deliverable |
| POST | `/external-jobs` | Submit an approved spec to HF Jobs |
| GET | `/external-jobs` | List jobs by project, issue, or suite |
| GET | `/external-jobs/{id}` | Read job state and result |
| GET | `/external-jobs/{id}/logs` | Read the stored log tail |
| POST | `/external-jobs/{id}/sync` | Reconcile status, logs, metrics, output files, and W&B |
| POST | `/external-jobs/{id}/retry` | Retry the exact stored spec snapshot |
| POST | `/external-jobs/{id}/cancel` | Cancel a provider job |

Experiment specs support `source.type = "github"` for an existing repository script or `"inline"` for agent/user-authored code. Inline scripts can be committed to an agent branch and optional draft PR before submission. Approval is required, and submission is a separate explicit action. Approval resolves a GitHub ref to a commit SHA and model/dataset/space volumes to immutable revisions before the approved JSON is stored.

Experiment volumes declare `type`, `source`, `revision`, `mount_path`, and input/output mode. Model, dataset, and Space inputs are mounted read-only. Writable outputs use a bucket volume and a job-specific prefix so repeated runs cannot overwrite each other's files. Suite approval covers a shared base spec, explicit cases, parameter values, and an aggregate budget. Job retry uses the original spec snapshot; suite submission can retry failed/cancelled cases without duplicating successful cases.

Suite edits reset approval and create a new job cohort after re-approval; jobs from prior suite revisions are not mixed into the current comparison. Retries use the suite and case snapshots stored on the original job. Artifact decisions append an `approval_history` record with actor, timestamp, note, content hash, and spec hash; the comparison and promotion payload include the approval tied to the job's suite revision.

`estimated_cost_usd` is a hardware-price estimate. `actual_cost_usd` remains null until a provider-billing reconciliation source is available; it is no longer populated from the estimate.

## Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/ready` | Database and artifact-storage readiness |
