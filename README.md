# Markovian

### Because Data Science Projects aren't Linear

A private, Docker-first **project control center for software and data-science work**. It combines a Linear-style work graph with supervised agent runs, durable approvals, and isolated execution through PyAgent.

> **Status:** private development preview. Both vertical slices are verified end to end: GitHub issue-to-PR delivery and approved HF Jobs with W&B tracking, including agent-authored scripts committed to a branch and result artifacts attached to the issue.

## What works today

### Work graph and boards

- Workspace-scoped projects, milestones, deliverables, issues, workflow states, and activity
- Dedicated Projects page with search/filtering and drag-and-drop project boards
- Project views for boards, milestones, deliverables, repository links, and promoted experiment evidence
- Project deletion and GitHub connection deletion with local dependent-record cleanup
- Inline project status changes plus milestone/deliverable editing and status tracking
- Issue detail pages with state, priority, estimate, milestone/deliverable links, artifacts, and agent runs
- Issue creation, editing, deletion, and project-local issue numbers
- Project Planner proposals that create milestones/deliverables/issues only after approval

### Agent workflows

- **Project Planner:** turns a project brief into a reviewable changeset
- **Software Engineer — planning:** inspects a linked repository and produces a read-only implementation plan
- **Software Engineer — execution:** after plan approval, edits code and runs tests in an isolated container; the control center commits, pushes an agent branch, and opens a draft PR
- Editable Markdown implementation plans with version selection and sanitized rendering
- Feedback-driven plan revisions that create new draft versions from the exact prior plan and reviewer context
- Durable runs, run events, tool invocations, proposals, approvals, and artifacts
- PR/check state, review feedback, idempotent PR creation, and same-branch continuation runs
- Run Center with filtering, SSE event replay, tool audit, artifacts, cancellation, and retry
- Full run trace view with rendered messages, reasoning, tool calls/results, and JSON copy/download
- Inbox for plan/continuation approvals, failures, PR feedback, and completed execution
- Token/cost usage accounting with per-run budget guards
- Playwright browser coverage, PostgreSQL integration tests, and backup/restore drills
- Run-scoped MCP tool gateway with per-agent authorization and audit records
- Deterministic fake runtime for offline development and tests

### Integrations

- GitHub App manifest flow, installation, repository discovery, and project links
- Provider-neutral Git connector boundary for GitHub Enterprise, GitLab, and Gitea
- Optional signed GitHub webhooks with asynchronous, idempotent processing
- Manual and periodic PR reconciliation when public webhook ingress is unavailable
- Hugging Face Inference Providers, OpenAI, Ollama, and custom OpenAI-compatible model profiles with per-agent model overrides
- Hugging Face Jobs and W&B connections with encrypted credentials
- Experiment specs with GitHub or agent-authored scripts, approval/budget checks, job reconciliation, and W&B result links
- Guided experiment and suite editors with hardware discovery, volume mounts, and an advanced JSON fallback
- Repeatable experiment suites with immutable script/data/model revisions, aggregate budgets, metric/cost comparison, and deliverable promotion
- Read-only model/dataset/Space volumes and job-scoped writable bucket outputs with output-file indexing
- Double-gated live-suite smoke harness with JSON evidence for provider-backed acceptance testing
- Provider-independent agent evaluation harness with hidden acceptance tests and nightly-run scaffolding
- Encrypted model API keys and per-agent model assignment
- Hugging Face organization billing through the `X-HF-Bill-To` header
- RustFS S3-compatible artifact storage

### Identity and administration

- Local username/password authentication with Argon2id and secure HTTP-only sessions
- Optional OIDC single sign-on with verified-email enforcement
- Owner/admin/member roles and admin-managed team accounts
- One-time owner setup screen or environment bootstrap
- Account lockout, password reset, and session revocation

## Architecture

```text
Browser
  │
  ▼
Next.js web
  │ /api/* rewrite
  ▼
FastAPI api ─────────────────────── PostgreSQL
  │                                  RustFS
  │
  └──── agent_runs / events ──────── worker
                                      │
                        ┌─────────────┴──────────────┐
                        ▼                            ▼
                  private PyAgent              Docker executor
                  (project planning)                 │
                                                     ▼
                                              isolated agent run
                                              ├── PyAgent + workspace
                                              ├── MCP + run capability ──▶ tool gateway
                                              └── HTTPS via egress proxy
                                                     │
                                                     ▼
                                       allowlisted providers and GitHub
```

The browser never connects to PyAgent, the tool gateway, or the executor. The application owns work state, run state, approvals, credentials, and audit records. PyAgent is an execution runtime, not the system of record.

### Containers

| Service | Purpose | Host exposure |
|---|---|---|
| `web` | Next.js UI | `127.0.0.1:13000` |
| `api` | FastAPI, migrations, auth, work graph | `127.0.0.1:18000` |
| `worker` | Claims runs, streams events, finalizes execution | none |
| `pyagent` | Private planning runtime | none |
| `tool-gateway` | Run-scoped MCP tools and invocation audit | none |
| `egress-proxy` | Allowlisted model/provider egress from isolated agents | none |
| `executor` | Isolated agent containers; sole Docker-socket holder | none |
| `postgres` | System of record | none |
| `rustfs` | S3-compatible artifact storage | console on `127.0.0.1:19001` |

Host ports can be changed with `WEB_PORT`, `API_PORT`, and `RUSTFS_CONSOLE_PORT`.

## Quick start

### Prerequisites

- Docker with Compose
- A model provider for real agent runs, or use the deterministic fake runtime
- No local Python or Node installation is required for the containerized path

### Start

```bash
cp .env.example .env
# Change SECRET_KEY, database/RustFS credentials, and executor secret.
docker compose up --build
```

Open:

- Web: <http://127.0.0.1:13000>
- API docs: <http://127.0.0.1:18000/docs>
- RustFS console: <http://127.0.0.1:19001>

On first launch, create the owner account in the browser. Alternatively set `BOOTSTRAP_OWNER_EMAIL` and `BOOTSTRAP_OWNER_PASSWORD` in `.env` before starting the API.

The default RustFS development credentials are `rustfsadmin` / `rustfsadmin`. Change them before using the server beyond a disposable local environment.

### Offline mode

```bash
AGENT_RUNTIME=fake docker compose up --build
```

The fake runtime is deterministic and is also used by the automated tests.

## Configuration

### Authentication

`AUTH_MODE=authenticated` is the default.

- Local passwords use Argon2id.
- Sessions use random 256-bit tokens stored only as SHA-256 hashes.
- Cookies are HTTP-only and SameSite=Lax; set `SESSION_COOKIE_SECURE=true` behind HTTPS.
- Five failed attempts temporarily lock an account for 15 minutes.
- Owners/admins create team accounts from **Settings → Team**; there is no open registration.

For isolated development only, `AUTH_MODE=development` restores a seeded identity and bypasses login. Never use it on a shared or exposed server.

#### OIDC

Configure the provider callback as:

```text
http://localhost:18000/api/v1/auth/oidc/callback
```

Then set:

```dotenv
OIDC_ENABLED=true
OIDC_DISPLAY_NAME=Company SSO
OIDC_CLIENT_ID=...
OIDC_CLIENT_SECRET=...
OIDC_SERVER_METADATA_URL=https://idp.example.com/.well-known/openid-configuration
OIDC_REDIRECT_URI=http://localhost:18000/api/v1/auth/oidc/callback
OIDC_ALLOWED_DOMAINS=["example.com"]
OIDC_AUTO_PROVISION=false
```

With auto-provisioning disabled, an owner/admin must create the user first; the first verified OIDC login links by email. With auto-provisioning enabled, `OIDC_ALLOWED_DOMAINS` is required. The first OIDC user can initialize an empty workspace as owner.

### Model providers

Open **Settings → Models** to add a profile. Keys are encrypted with a key derived from `SECRET_KEY` and are never returned by the API.

For Hugging Face Inference Providers:

1. Choose **Hugging Face Inference Providers**.
2. Use `https://router.huggingface.co/v1`.
3. Enter a model such as `Qwen/Qwen2.5-Coder-32B-Instruct`.
4. Paste a Hugging Face token with inference permissions.
5. If billing is centralized, enter the **Billing organization**; it is sent as `X-HF-Bill-To`.
6. Save, test, and assign the profile to an agent or make it default.

Multiple profiles may use the same provider. Profile names must be unique within the workspace and contain lowercase letters, numbers, and hyphens, starting with a letter. To use different models from the same provider without duplicating credentials, assign the same profile to multiple agents and set a per-agent **Model override** under **Agent models**. The override is passed to PyAgent as the agent's model while retaining the profile's provider, endpoint, and credentials.

A `402 Payment Required` response indicates an account/organization billing or credit issue. Check Inference Providers credits or configure the billing organization. For HF Jobs, set the connection namespace to a user/organization with Jobs credits or billing enabled; a token can be valid even when its personal namespace cannot pay for jobs.

Profiles are synchronized into PyAgent at run time. Create and update payloads differ: PyAgent forbids `name` on profile updates, and its `headers` field is a complete replacement mapping. Agent model overrides are synchronized as the PyAgent agent's `model` field.

### GitHub App

Open **Settings → Integrations → Connect GitHub**.

- The manifest flow creates a private GitHub App and stores its App ID, slug, installation ID, and encrypted credentials.
- Install the app on the account/organization and grant access to repositories.
- Load repositories and link one to a project.
- For local development, leave `PUBLIC_API_URL` blank and `GITHUB_WEBHOOKS_ENABLED=false`. Installation and repository sync work; webhooks are disabled.
- To receive webhooks, set `PUBLIC_API_URL` to a public tunnel URL and `GITHUB_WEBHOOKS_ENABLED=true` before creating the app.

The connector is provider-neutral. GitHub Enterprise uses configurable API/HTML base URLs; GitLab and Gitea can implement the same connector contract later.

### Why not just use GitHub's MCP server?

MCP is the agent-facing tool protocol, not the system of integration. The application still needs installation lifecycle, credential management, repository links, webhooks, and consistent policy across providers. External MCP servers may be added later as optional tool sources, but first-party connectors remain authoritative.

## Using the agent workflows

### Project planning

1. Create a project.
2. Choose **Plan with agent**.
3. Review the proposed changeset.
4. Approve or reject it. Nothing is written until approval.

### Issue implementation planning

1. Link a repository to the project.
2. Open an issue and choose **Plan implementation**.
3. The Software Engineer inspects the repository read-only and saves an implementation plan.
4. Edit the Markdown plan if needed, or choose **Request changes** to send natural-language feedback/additional context. The agent produces a new draft plan version linked to the exact prior plan; approved plans remain stable.
5. Editing an approved plan resets it to draft.

### Approved execution

1. Approve the implementation plan.
2. Choose **Execute plan**.
3. The agent edits files and runs tests in an isolated workspace.
4. The control center commits, pushes an agent branch, and opens a draft PR.
5. Review the PR, diff, execution summary, and test evidence from the issue.
6. Refresh PR/check state, select review feedback, and prepare a continuation.
7. Approve the continuation to update the same branch and PR.

Webhooks never start agent runs automatically. A continuation requires an explicit human approval bound to the selected feedback. The agent does not merge, push to protected branches, or hold the push credential. The executor uses a short-lived installation token for the push.

### Experiment jobs

1. Connect Hugging Face Jobs and W&B under **Settings → Integrations**.
2. Open an issue and choose **New experiment**, or ask the Experimenter to draft one.
3. Choose an existing GitHub script or provide an inline script. Inline scripts can be committed to an agent branch before submission.
4. Review and approve the experiment specification, including hardware, timeout, and budget.
5. Submit the approved job. The control center records the script commit SHA, HF job ID, and deterministic W&B run ID.
6. Monitor status, logs, metrics, and the result artifact from the issue.

### Experiment suites

1. Add dataset/model inputs and bucket outputs to the experiment definition. Approval resolves script refs and dataset/model/Space revisions to immutable commits.
2. Choose **New suite**, define explicit cases and parameter/environment overrides, select a comparison metric, and set an aggregate budget.
3. Approve the suite once, then select **Submit suite**. Each case runs as a separately auditable HF Job.
4. Compare W&B summary metrics, durations, and estimated costs. The configured metric direction identifies the best completed case.
5. Choose **Promote** to attach the selected result and its script, volume, job, metric, and cost provenance to a deliverable.

Missing cases are submitted idempotently. **Retry failed** does not duplicate successful cases, and retry spend counts against the approved aggregate budget. `actual_cost_usd` remains null until provider-billing reconciliation exists; displayed hardware costs are estimates.

Submission requires both an approved spec and an explicit submit action. Provider credentials are injected as job secrets and never placed in specs, commands, run events, or tool arguments.

## Agent roles

Definitions live in `packages/agent-definitions/*.yaml` and are validated against the tool registry at startup.

Agent tool loops are **unlimited by default** (`max_iterations: -1`). The control-center run timeout, cancellation, approval policy, and isolated executor remain the outer safety bounds. Set a positive `max_iterations` value in a role definition when a finite loop limit is preferred.

| Agent | State | Capabilities |
|---|---|---|
| Project Planner | enabled | Read project context and propose changesets; cannot apply them |
| Software Engineer | enabled | Read/plan; after approval, edit/test in isolation and prepare a draft PR |
| Code Reviewer | disabled | Read-only repository/project/metric review |
| Experimenter | enabled | Proposes experiment specs and scripts; approved jobs run on HF with W&B tracking |

The runtime synchronizes definitions to PyAgent and updates stale tool allowlists. Model assignment is managed in the UI and survives YAML reseeds.

## Security boundaries and limitations

This is a private-server development preview, not a hardened multi-tenant SaaS.

- Use `AUTH_MODE=authenticated`, HTTPS, secure cookies, and non-default secrets before inviting users.
- Only the executor has Docker socket access. Agent containers are non-root, read-only root filesystems with dropped capabilities and resource limits.
- Agent containers use internal-only Docker networks and an allowlisting egress proxy; custom model-provider domains must be added to `AGENT_EGRESS_ALLOWED_DOMAINS`. Local/private endpoints require `AGENT_EGRESS_ALLOW_PRIVATE_HOSTS`.
- The executor is privileged infrastructure and must remain private.
- The worker is single-process and recovers interrupted runs on startup. Multi-worker operation needs leases and heartbeats.
- Model API keys are available to the runtime that calls the provider; GitHub push credentials are short-lived and used only by the executor.
- Repository/issue/tool content is untrusted input. Prompt injection must not be able to expand tool permissions.
- Plan/patch content currently lives in PostgreSQL; RustFS is provisioned for larger artifact payloads and future retention policies.
- Rate limiting is process-local and session-scoped; multi-worker deployments need a shared limiter.
- HF Jobs run on provider infrastructure, outside the local executor sandbox. Review scripts, volumes, output buckets, and budgets before approval.
- Dataset/model volume revisions are pinned at approval, but the contents they reference and any uploaded output remain untrusted input.
- Hardware costs are estimates until a provider-billing reconciliation source is available.
- Continue to verify GitHub, HF Jobs, and W&B behavior against disposable resources for each deployment.
- Existing GitHub Apps must add review event subscriptions in their app settings; installation owners may then need to approve the change.

See [`docs/SECURITY.md`](docs/SECURITY.md) for the threat model and production checklist.

## Development

### Backend

```bash
cd apps/api
uv sync
uv run pytest
uv run ruff check control_center tests alembic
uv run ruff format --check control_center tests alembic
```

An optional PostgreSQL integration test verifies `SKIP LOCKED` run claiming. Point it only at a disposable database:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:55432/postgres \
  uv run pytest tests/test_postgres_integration.py
```

### Frontend

```bash
cd apps/web
npm install
npm run typecheck
npm run build
```

### Browser tests

With the stack running, install Chromium once and run Playwright:

```bash
cd apps/web
npx playwright install chromium
npm run test:e2e
```

For authenticated stacks, set `E2E_SESSION_TOKEN` to a valid session token. In development-auth mode, no token is needed. `E2E_BASE_URL` defaults to `http://127.0.0.1:13000`.

### Validation and evaluation harnesses

```bash
make eval-smoke     # deterministic test of the evaluation harness itself
make suite-smoke    # real HF/W&B jobs; requires explicit gates and configuration
```

The live suite harness is manual because it submits paid provider jobs. Follow [`docs/LIVE_SUITE_VALIDATION.md`](docs/LIVE_SUITE_VALIDATION.md) for prerequisites, budget controls, evidence, and cleanup. See [`evals/README.md`](evals/README.md) to connect a real agent command for nightly evaluations.

### Useful commands

```bash
make ps
make logs
make test-api
make down
```

### Migrations

```bash
cd apps/api
DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head
```

The API container runs `alembic upgrade head` on startup.

## Repository layout

```text
apps/
  api/                    FastAPI, SQLAlchemy, worker, executor, migrations, tests
  web/                    Next.js application
packages/
  agent-definitions/      Versioned role and tool-permission definitions
infra/
  pyagent/                Private PyAgent image
docs/
  adr/                    Architecture decision records
  API.md                  API guide
  OPERATIONS.md           Operations runbook
  SECURITY.md             Security model and production checklist
compose.yaml              Private-server container topology
PLAN.md                   Product/technical roadmap and current status
AGENTS.md                 Guidance for coding agents
CONTRIBUTING.md           Development workflow
```

## Documentation

- [`PLAN.md`](PLAN.md) — current status, architecture, and roadmap
- [`docs/API.md`](docs/API.md) — API conventions and endpoint map
- [`docs/OPERATIONS.md`](docs/OPERATIONS.md) — deployment, backup, upgrade, and troubleshooting
- [`docs/SECURITY.md`](docs/SECURITY.md) — trust boundaries and production checklist
- [`docs/LIVE_SUITE_VALIDATION.md`](docs/LIVE_SUITE_VALIDATION.md) — gated live HF/W&B suite acceptance procedure
- [`evals/README.md`](evals/README.md) — agent evaluation harness and nightly scheduling
- [`docs/adr/`](docs/adr/) — architecture decision records
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — local development and contribution workflow
- [`CHANGELOG.md`](CHANGELOG.md) — notable changes
- [`AGENTS.md`](AGENTS.md) — guidance for coding agents
