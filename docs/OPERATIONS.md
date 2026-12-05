# Operations Runbook

## Scope

This runbook covers the private Docker Compose deployment. It is not a production HA guide.

## Service map

| Service | Purpose | Health check |
|---|---|---|
| `web` | Next.js UI | `http://127.0.0.1:13000` |
| `api` | FastAPI, auth, migrations | `GET /api/v1/health`, `/api/v1/ready` |
| `worker` | Run claiming, streaming, execution finalization | container logs |
| `pyagent` | Shared planning runtime | private `/health` |
| `tool-gateway` | Run-scoped MCP tools | private `/health` |
| `egress-proxy` | Allowlisted model/provider egress | TCP `3128` on internal networks |
| `executor` | Isolated agent containers | private `/health` |
| `postgres` | System of record | `pg_isready` |
| `rustfs` | S3-compatible artifacts | console on `127.0.0.1:19001` |

Only `web`, `api`, and the RustFS console are published, on loopback by default.

## Start, stop, and inspect

```bash
cp .env.example .env
# Edit secrets and provider settings first.
docker compose up --build -d
docker compose ps
docker compose logs -f api worker
```

Stop without deleting data:

```bash
docker compose down
```

Stop and delete all application data, including executor-created run volumes:

```bash
containers=$(docker ps -aq --filter 'name=^cc-agent-' || true)
[ -z "$containers" ] || docker rm -f $containers
volumes=$(docker volume ls -q --filter 'name=^cc-agent-workspace-' || true)
[ -z "$volumes" ] || docker volume rm -f $volumes
docker compose down --volumes --remove-orphans
```

## First-run checklist

1. Set non-default `SECRET_KEY`, database, RustFS, and executor secrets.
2. Start the stack and open `http://127.0.0.1:13000`.
3. Create the owner account, or configure `BOOTSTRAP_OWNER_*` before startup.
4. Add a model profile under **Settings → Models** and test it.
5. Connect GitHub under **Settings → Integrations**, install the app, and link a repository to a project.
6. Create a project and test the Project Planner proposal flow.
7. Open an issue and test read-only implementation planning before enabling execution.

## Configuration reference

Important `.env` values:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Session signing and encryption-key derivation |
| `AUTH_MODE` | `authenticated` or test-only `development` |
| `SESSION_COOKIE_SECURE` | Set `true` behind HTTPS |
| `PUBLIC_API_URL` | Public callback/webhook base URL |
| `GITHUB_WEBHOOKS_ENABLED` | Enable webhooks only with reachable ingress |
| `OIDC_*` | OIDC provider configuration |
| `DATABASE_URL` | PostgreSQL connection |
| `RUSTFS_ACCESS_KEY` / `RUSTFS_SECRET_KEY` | Artifact-store credentials |
| `AGENT_RUNTIME` | `pyagent` or `fake` |
| `EXECUTOR_SHARED_SECRET` | Worker-to-executor authentication |
| `AGENT_RUN_TIMEOUT_SECONDS` | Outer run timeout, including unlimited tool loops |
| `PYAGENT_MAX_ITERATIONS` | Default PyAgent tool-loop limit; `-1` is unlimited |
| `AGENT_EGRESS_ALLOWED_DOMAINS` | Comma-separated model/provider/GitHub domains available through the egress proxy |
| `AGENT_EGRESS_ALLOW_PRIVATE_HOSTS` | Explicit hosts allowed to resolve to private addresses |
| `AGENT_RUN_MAX_TOTAL_TOKENS` | Default per-run token budget; `0` is unlimited |
| `AGENT_RUN_MAX_COST_USD` | Default per-run estimated-cost budget; `0` is unlimited |
| `AGENT_INPUT_COST_PER_MILLION_TOKENS` / `AGENT_OUTPUT_COST_PER_MILLION_TOKENS` | Rates used for cost estimates |
| `RATE_LIMIT_*` | Process-local API/auth/webhook rate limits |
| `RETENTION_*` | Webhook, run-event, and feedback retention windows |
| `ISOLATED_AGENT_SLUGS` | Roles that use per-run containers |

Model profiles and GitHub App credentials are stored in PostgreSQL, not `.env`.

## Backups

### PostgreSQL

```bash
docker compose exec -T postgres pg_dump \
  -U "${POSTGRES_USER:-control_center}" \
  -d "${POSTGRES_DB:-control_center}" \
  > control-center-$(date +%Y%m%d-%H%M%S).sql
```

Restore into an empty database:

```bash
cat backup.sql | docker compose exec -T postgres psql \
  -U "${POSTGRES_USER:-control_center}" \
  -d "${POSTGRES_DB:-control_center}"
```

### RustFS and PyAgent data

Back up the named volumes with your normal Docker volume backup process. At minimum, protect:

- `postgres-data`
- `rustfs-data`
- `pyagent-data`
- `agent-workspaces` if retained workspaces matter

Test restores regularly. Database backups do not include RustFS objects or PyAgent profile files.

### Automated restore drill

Run the non-destructive restore verification against the Compose deployment:

```bash
make backup-drill
```

The script dumps PostgreSQL, restores into a temporary database, compares row counts for core tables, verifies the Alembic revision, and drops the temporary database.

## Upgrades

1. Back up PostgreSQL and volumes.
2. Review migration files and release notes.
3. Rebuild and start:

```bash
docker compose build
docker compose up -d
```

The API runs `alembic upgrade head` on startup. Check logs before declaring the upgrade successful.

Rollback requires restoring the pre-upgrade database backup; do not assume migrations are reversible.

## Common operations

### Switch to offline fake runtime

```bash
AGENT_RUNTIME=fake docker compose up -d worker
```

### Recreate only the web/API after code changes

```bash
docker compose build api web
docker compose up -d api web
```

### Inspect a run

Open **Run Center → run detail** for SSE event replay, tool calls, artifacts, cancellation, and retry. Alternatively use the API:

```text
GET /api/v1/agent-runs/{id}
GET /api/v1/agent-runs/{id}/events
GET /api/v1/agent-runs/{id}/tool-invocations
```

### Run hardening checks

```bash
make test-api          # unit/integration tests
make test-e2e          # Playwright browser tests
make backup-drill      # PostgreSQL restore verification
```

`test-e2e` expects the stack at `E2E_BASE_URL` (default `http://127.0.0.1:13000`). Set `E2E_SESSION_TOKEN` for authenticated stacks.

### Verify public webhook ingress

Start a temporary HTTPS tunnel to the API, then run:

```bash
make webhook-smoke WEBHOOK_PUBLIC_BASE_URL=https://your-tunnel.example
```

The smoke test sends a signed synthetic PR event through the public URL, verifies deduplication, waits for worker processing, and removes its test records.

### Clean up stale agent containers

The executor reaps stale containers. To inspect or remove them manually:

```bash
docker ps -a --filter 'name=^cc-agent-'
docker rm -f <container>
docker volume ls --filter 'name=^cc-agent-workspace-'
```

## Troubleshooting

### Hugging Face 402

The provider rejected the request for billing/credit reasons. Check Inference Providers credits and, for Team/Enterprise billing, set the profile's **Billing organization** (`X-HF-Bill-To`).

### PyAgent profile sync 422 mentioning `name`

PyAgent forbids `name` on profile updates. The application sends separate create/update payloads. If you see this on an older build, upgrade the API and worker.

### GitHub App cannot be created locally

Leave `PUBLIC_API_URL` blank and `GITHUB_WEBHOOKS_ENABLED=false`. The manifest uses a disabled placeholder webhook. Repository discovery and manual sync still work. Enable webhooks only when GitHub can reach the API.

### Newly granted repository is not visible

Repository discovery refreshes the GitHub installation token before listing repositories. If a newly granted repository is still missing:

1. Confirm it is selected in the GitHub App installation's **Repository access** settings.
2. Call the repository discovery endpoint again.
3. Check that the installation is still active and the App has metadata read access.
4. If an `installation_repositories` webhook arrived, the API invalidates its cached token automatically.

### Executor runtime does not become ready

Inspect `docker compose logs executor` and the `cc-agent-<run-id>` container before cleanup. For private repositories, clone credentials are supplied through Git's inline credential-helper configuration rather than an executable file in `/tmp`, which is mounted noexec. Continuation runs fetch the PR branch and check out `FETCH_HEAD`; failures are recorded on the run after the worker rolls back its setup transaction.

### Executor cannot access Docker

The executor is the only service with the Docker socket and runs as root in the Compose file. Verify the socket mount and Docker Desktop file-sharing settings.

### Run stuck in preparing/running

Restart the worker. The single-worker recovery path marks interrupted runs failed. Multi-worker deployments require leases/heartbeats before this behavior is safe.

Cancellation is durable: the API revokes the run capability, records a terminal event, and asks the executor to stop the container. Use **Run Center** to inspect the event and tool audit trail.

### PR state is stale

1. Open the issue and choose **Refresh** on the pull-request panel, or call `POST /api/v1/pull-requests/{id}/sync`.
2. Check that the GitHub connection is active and the App installation can read the repository.
3. If webhooks are enabled, inspect `webhook_deliveries` for `received`, `failed`, or `rejected` rows.
4. The worker processes pending deliveries automatically and reconciles open PRs every 60 seconds.

The worker retries failed webhook processing up to five attempts. A rejected signature is never processed. Webhook delivery never starts an agent run automatically.

### Upgrade GitHub App event subscriptions

New manifests subscribe to `pull_request_review` and `pull_request_review_comment` in addition to PR, check, and issue-comment events. For an existing GitHub App, add these events in the App settings first; the account/organization owner may then need to approve the changed installation permissions.

### Model profile deleted but agent still references it

Current builds clear agent assignments when a profile is deleted. Recreate the profile or assign another one under **Settings → Models**.

## Logs and diagnostics

```bash
docker compose logs -f api
docker compose logs -f worker
docker compose logs -f executor
docker compose logs -f tool-gateway
docker compose logs -f egress-proxy
docker compose logs -f pyagent
```

Run events and tool invocations are also persisted in PostgreSQL and exposed through the API.
