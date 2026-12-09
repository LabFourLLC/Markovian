# Project Control Center: Product and Technical Plan

## Status legend

- **Done** — implemented and exercised in the private Docker environment
- **In progress** — partially implemented or awaiting hardening
- **Next** — recommended next implementation target
- **Later** — intentionally deferred

## 1. Current implementation status

The repository is no longer an empty scaffold. It contains a working private-server control center with two agent interaction patterns: project-level changesets and issue-level implementation plans/execution.

| Area | Status | Notes |
|---|---|---|
| Docker Compose topology | Done | `web`, `api`, `worker`, `pyagent`, `tool-gateway`, `executor`, `postgres`, `rustfs` |
| Local + OIDC authentication | Done | Argon2id, hashed sessions, lockout, admin-managed users, owner/admin/member roles |
| Work graph | Done | Projects, milestones, deliverables, issues, workflow states, activity, boards |
| Project Planner | Done | Structured changeset, persistent pending proposal, approve/reject, transactional apply |
| Model providers | Done | HF Inference Providers, OpenAI, Ollama, custom OpenAI-compatible; encrypted keys; per-agent profile assignment and model overrides |
| GitHub App connection | Done | Manifest flow, installation, repository discovery, project links, signed webhook ingestion |
| Provider-neutral Git boundary | Done | GitHub first; GitHub Enterprise base URLs; GitLab/Gitea contract reserved |
| Run-scoped MCP tool gateway | Done | Capability tokens, tool allowlists, approval policy, invocation audit |
| Isolated Docker executor | Done | Per-run non-root containers, resource limits, workspace/clone, cleanup/reaping |
| Issue implementation planning | Done | Read-only repository inspection; Markdown plan artifact; editable plans; feedback-driven draft revisions |
| Approved execution to draft PR | Done | Branch, edits/tests, commit, push, draft PR, patch/summary artifacts |
| PR/check synchronization | Done | Webhook processing, polling fallback, issue/board UI, GitHub Actions checks, and review state verified live |
| Review-feedback continuation | Done | Approval-bound same-branch/same-PR continuation verified against a private GitHub repository |
| Run Center and Inbox | Done | Browser-tested operations, SSE replay, full message/reasoning trace with JSON export, usage/budget visibility, retry/cancel |
| Hugging Face Jobs + W&B execution | Done | Live HF Job submitted from an agent-authored script commit; W&B metrics and result artifact verified |
| Experiment suites | In progress | Suite implementation and deterministic tests complete; gated live smoke harness added; multi-job live validation remains |
| Web experience | In progress | Grouped navigation, project status controls, editable milestones/deliverables, repository linking, clickable/drag-overlay boards, and guided experiment editors landed; broader UX polish continues |
| Multi-worker leases/HA | Later | Single worker with startup recovery |
| Production hardening | In progress | Egress/executor hardening, connector failure tests, eval harness, Playwright, and backup drills implemented; live evals and independent threat review remain |

See `README.md` for operating instructions and `docs/` for API, operations, security, and ADRs.

## 2. Product thesis

Build a **system of action for software and data-science work**, not a project tracker with a chat panel.

The application has three connected layers:

1. **Work graph** — projects, milestones, deliverables, issues, workflow states, activity, and artifacts.
2. **Agent control plane** — conversations, plans, approvals, runs, tool calls, external jobs, costs, and audit history.
3. **Connected execution plane** — isolated workspaces and narrowly scoped connectors for GitHub, Hugging Face, W&B, and future services.

The central interaction is:

> Select or create work, give an agent an objective, review its plan, approve consequential actions, and inspect the resulting evidence.

Evidence can be a pull request, passing tests, a dataset analysis, an experiment, a model artifact, a deployment, or a research summary.

### Product principles

- Optimize for a human supervising agents, not unattended autonomy.
- Keep external systems authoritative for their native data.
- Treat agent output as proposed work until policy and, where required, a human approves it.
- Make the two vertical slices excellent before pursuing broad feature parity.
- Keep permissions independent of prompts and model behavior.

## 3. Scope strategy

### Vertical slice A: software delivery — implemented

**Issue → read-only implementation plan → approval → isolated edit/test → agent branch → draft PR → evidence**

Implemented and exercised against `jacobrenn/PersonalCloud` and the disposable private `jacobrenn/TestRepo` validation repository:

- GitHub App installation and repository linking
- isolated clone and read-only planning
- editable Markdown plan artifacts
- explicit plan approval
- isolated execution with diff/summary artifacts
- backend-controlled commit/push and draft PR creation

The implementation now includes PR/check synchronization, review-feedback continuation, and richer evidence display. Live provider verification and browser E2E coverage remain.

### Vertical slice B: data science — in progress

**Experiment issue → generated HF Job specification → approval/budget check → HF Job → W&B tracking → result summary attached to the issue/deliverable**

The connector, specification, script provenance, approval, reconciliation, and W&B result paths are implemented and verified with a live HF Job and W&B run.

## 4. Current architecture

```text
Next.js web application
        |
        | REST + SSE
        v
FastAPI modular monolith
  ├── Work graph, auth, and workspace membership
  ├── Agent runs, events, proposals, approvals, artifacts
  ├── Model-provider profiles and encrypted secrets
  ├── Integration connections and webhook ingestion
  ├── External experiment jobs and W&B result linkage
  └── Context construction and policy services
        |
        +----------------> PostgreSQL
        +----------------> RustFS (S3-compatible artifacts)
        |
        v
Background worker
  ├── Private PyAgent runtime for project planning
  └── Docker executor for isolated coding runs
        |
        v
Per-run agent environment (internal networks only)
  ├── PyAgent + isolated workspace
  ├── Git clone and tool execution
  └── Run-scoped MCP configuration
        |
        +----------------> Internal tool gateway
        |                   ├── Project tools
        |                   ├── GitHub tools
        |                   └── HF/W&B experiment tools
        |
        v
Allowlisting egress proxy
  └── Model providers, GitHub, package registries
```

### Stack

| Area | Current choice |
|---|---|
| Frontend | Next.js, React, TypeScript, TanStack Query, dnd-kit, sanitized Markdown |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Database | PostgreSQL |
| Background work | Application-owned run state with a single worker and row locking |
| Live updates | Persisted run events with SSE support; some UI surfaces currently poll |
| Artifacts | PostgreSQL for plans/patches/metadata; RustFS provisioned for larger payloads |
| Agent runtime | PyAgent 0.18.3 behind an internal adapter |
| Agent tools | Internal run-scoped MCP gateway plus isolated workspace tools |
| Authentication | Local Argon2id accounts and optional OIDC |
| Secrets | Fernet encryption derived from `SECRET_KEY`; hashed session tokens |
| Local/production baseline | Docker Compose; per-run Docker containers |

### Important runtime boundaries

- PyAgent is never exposed to browsers or the public network.
- The browser talks only to the application API.
- The executor is the only service with Docker socket access.
- Agent containers are non-root, use read-only root filesystems, drop capabilities, and have resource limits.
- Agent containers attach only to internal Docker networks; the egress proxy denies arbitrary internet access and private-address targets by default.
- The application persists run state independently of PyAgent logs or checkpoints.

## 5. Implemented domain model

### Identity and access

- `User`, `Workspace`, `Membership`, `AuthSession`
- `ModelProfile` with encrypted API key and optional billing organization
- `AgentDefinition` with revisioned role, prompt, model profile, per-agent model override, and tool allowlist

### Work graph

- `Project`, `Milestone`, `Deliverable`, `Issue`, `WorkflowState`
- `ActivityEvent`
- `Artifact` with content, approval status, approver, and metadata

Boards are views over issues, not separate containers.

### Agent control plane

- `AgentRun` with mode, status, context, messages, model/profile, source artifact, and tool scope
- `RunEvent` with run-local sequence numbers
- `ToolInvocation` with redacted arguments, status, result, and external references
- `Proposal` and `Approval` for project-planner changesets

Plan artifacts use `draft`, `approved`, and `rejected` states. Editing a plan resets it to `draft`.

### Integrations

- `IntegrationConnection` with non-secret config and encrypted credentials
- `ExternalResource` for repositories and provider resources
- `ProjectResourceLink`
- `WebhookDelivery` with provider delivery ID and signature status
- `ExternalJob` for HF Jobs/W&B runs, script provenance, budgets, logs, and results
- `RunUsageEvent` for per-LLM-call token/cost accounting

### Not yet modeled or implemented

- `Comment`, `Label`, `SavedView`, `AgentThread`
- `IssueExternalLink` as a dedicated table; PR links currently use artifacts

## 6. Agent roles and permissions

| Agent | State | Current behavior |
|---|---|---|
| Project Planner | Enabled | Reads project context and proposes changesets; cannot apply them |
| Software Engineer | Enabled | Read-only planning; approved execution can edit/test in isolation; backend handles commit/push/draft PR |
| Code Reviewer | Disabled | Read-only repository/project/metric review |
| Experimenter | Enabled | Proposes experiment specs/scripts; approved jobs run on HF with W&B tracking |

Permissions are defined in `packages/agent-definitions/*.yaml` and validated against the central tool registry. The runtime synchronizes definitions to PyAgent and updates stale allowlists. Tool-loop iterations are unlimited by default (`max_iterations: -1`); the run timeout and cancellation provide the outer bound.

### Tool policy examples

- Planning mode permits read tools plus proposal-only writes (`project.propose_changeset`, `experiment.propose_spec`, `artifact.write`).
- Execution requires an approved implementation plan.
- `github.create_branch` and `github.open_pull_request` require human approval in the agent policy; the backend performs the approved branch/PR operations directly.
- `github.merge_pull_request` and `github.push_protected_branch` are denied.
- HF job submission and deployment are reserved for the Experimenter with human approval/deny policies.

## 7. Safety and approval model

### Project planning

1. The agent returns a structured changeset.
2. The backend validates operation types, limits, and references.
3. A pending proposal is persisted.
4. A human approves or rejects it.
5. Approval applies the changes transactionally.

### Issue implementation

1. A read-only planning run inspects the repository and saves an implementation plan.
2. A human approves the exact plan. Editing it resets approval.
3. Execution creates a new run linked to the approved artifact.
4. The agent edits/tests in an isolated workspace.
5. The control center captures the diff, commits, pushes an agent branch, and opens a draft PR.
6. Merge and protected-branch operations remain denied.

### Cross-cutting rules

- Treat repository files, issues, web pages, and tool output as untrusted prompt-injection input.
- Never place secrets in prompts, run events, or tool-call logs.
- External writes require idempotency and audit records.
- Cancellation marks application state and terminates the runtime/sandbox; external jobs are reconciled separately.
- The agent does not hold the push credential; the executor uses a short-lived installation token.

## 8. Current API surface

The authoritative schema is available at `/docs` and `/openapi.json`. Major groups:

- `/api/v1/auth/*` — config, setup, login/logout, session, password, OIDC
- `/api/v1/users/*` — team administration
- `/api/v1/projects/*`, `/api/v1/issues/*`, `/api/v1/artifacts/*`
- `/api/v1/agents`, `/api/v1/agent-runs`, `/api/v1/proposals`
- `/api/v1/model-providers/presets`, `/api/v1/model-profiles/*`
- `/api/v1/integrations/*`, `/api/v1/projects/{id}/resources`

See `docs/API.md` for conventions and examples.

## 9. Delivery phases

### Phase 0: technical spikes — Done

- PyAgent HTTP/SSE runtime and agent definitions
- GitHub App manifest/installation and repository discovery
- Hugging Face Inference Providers profile synchronization
- Isolated Docker execution and MCP tool gateway
- RustFS artifact storage

### Phase 1: work-graph foundation — Done

- Projects, milestones, deliverables, issues, workflow states, activity
- Boards, issue detail pages, issue deletion
- Local/OIDC authentication and workspace membership
- PostgreSQL migrations and Docker Compose

### Phase 2: agent control plane — Done

- Durable runs/events, proposals, approvals, artifacts
- Project Planner changeset flow
- Model-provider profiles, per-agent assignment, and per-agent model overrides
- Run-scoped tool gateway and Docker executor
- Editable Markdown plans

### Phase 3: GitHub issue-to-PR — Mostly done

Done:

- GitHub App onboarding and repository linking
- Read-only implementation planning
- Approved execution in isolated workspace
- Branch creation, commit, push, and draft PR
- Patch/summary/PR artifacts

Implemented in the current working tree:

- PR/check state synchronization and reconciliation
- Review-comment/check-failure continuation runs on the same branch
- Run/PR evidence UI, Run Center, and Inbox

Completed live validation:

- Approved plan → isolated execution → draft PR
- PR/check/review synchronization, including GitHub Actions checks
- Requested-change feedback → approved continuation on the same branch and PR
- Private-repository clone, branch resume, retry, and event sequencing

Completed hardening validation:

- Signed webhook delivery exercised through a temporary public HTTPS tunnel
- Playwright coverage for planning, execution, feedback continuation, Run Center, and Inbox
- Internal-network egress denial and allowlisted provider access
- Backup/restore, budget, rate-limit, retention, and tenant-isolation tests

### Phase 4: Hugging Face Jobs + W&B — Done

Implemented and verified live:

- HF Jobs and W&B encrypted connections with test endpoints
- Versioned experiment specifications with GitHub or inline script sources
- Agent-authored inline scripts committed to an agent branch and draft PR
- Existing GitHub scripts resolved to an immutable commit SHA
- Approved job submission with hardware cost estimates and budget checks
- HF Jobs status/log/metric reconciliation and provider-correct W&B run links
- W&B metrics captured from summary or run history
- Experiment result artifacts attached to issues

Remaining enhancements:

- Provider billing reconciliation if a supported billing source becomes available

### Phase 5: private beta hardening — In progress

Done:

- Authentication, authorization, and encrypted provider credentials
- Non-root isolated execution, internal agent networks, and an allowlisting egress proxy
- Run-scoped tool capabilities and independent policy enforcement
- Token/cost usage accounting and per-run budget guards
- API rate limits, retention jobs, and cursor pagination
- Playwright browser tests and PostgreSQL `SKIP LOCKED` integration coverage
- Signed-webhook ingress smoke script and backup/restore drill
- Connector failure-path tests, credential-safe provider errors, and submission serialization
- Executor tmpfs, multicast/NAT64 egress, and metadata-address regression coverage
- Provider-independent agent evaluation harness with hidden acceptance tests
- Basic audit records and recovery of interrupted runs

Remaining:

- Multi-worker leases/heartbeats and a shared rate limiter
- Nightly evaluations against a real agent and independent threat-model review
- Broader PostgreSQL-backed connector contract and sandbox-escape coverage

### Phase 6: repeatable experiment suites — In progress

Implemented:

- Approved suite definitions with explicit cases, parameter/environment overrides, comparison metric direction, and aggregate budget.
- Deterministic per-case spec snapshots and idempotent job submission.
- GitHub script refs and dataset/model/Space volumes resolved to immutable revisions before approval.
- Read-only dataset/model inputs, job-specific writable bucket output prefixes, and output-file indexing.
- Comparison API/UI for W&B summary metrics, duration, status, and estimated cost.
- Explicit promotion of a completed case to a deliverable with an auditable activity event.
- Artifact decision history with actor, timestamp, note, content hash, and spec hash across suite revisions.
- Retry of failed cases without duplicating successful cases or exceeding the approved aggregate budget.
- Honest cost semantics: actual provider-billed cost remains unknown until billing reconciliation exists.
- A double-gated live smoke harness and runbook covering immutable provenance, two-case submission, idempotency, W&B reconciliation, bucket outputs, comparison, and promotion.

Remaining:

- Run live multi-job suite validation against disposable HF and W&B resources and record the evidence.
- Provider billing reconciliation if a supported source becomes available; the installed HF SDK exposes no billing API.
- Richer metric history visualization and additional connector contract coverage.

## 10. Recommended next steps

1. **Validate the experiment-suite milestone**
   - Run `make suite-smoke` against disposable HF/W&B resources using `docs/LIVE_SUITE_VALIDATION.md`.
   - Verify volume revisions, output-file indexing, retry accounting, and promoted provenance; retain the JSON evidence.
   - Add provider billing reconciliation only if a supported billing source becomes available.

2. **Hardening and evaluation**
   - Schedule `make eval` with a real agent command and track success, acceptance/rework, interventions, time, cost, and policy violations.
   - Complete independent threat-model review and broaden PostgreSQL-backed connector/sandbox coverage.
   - Add multi-worker leases/heartbeats and shared rate limiting when scaling requires them.

## 11. Testing and evaluation

Current coverage:

- 91 backend tests plus an optional PostgreSQL integration test covering work graph, auth, model profiles, integrations, experiment connectors, suites/comparison/promotion/revisions, tool gateway, planning, feedback-driven plan revision, run traces, execution provenance, PR synchronization/continuation, Run Center operations, executor regressions, recovery, budgets, retention, rate limits, egress policy, tenant isolation, connector outages, credential redaction, and `SKIP LOCKED` claiming
- 12 Playwright browser tests covering planning, feedback-driven plan revision, issue execution, PR feedback continuation, experiment submission, suite comparison/promotion, Run Center trace/JSON views, and Inbox
- Gated live-suite smoke harness with deterministic helper tests and JSON evidence output
- Agent evaluation harness with bug-fix, feature, and experiment-spec tasks plus hidden acceptance tests
- Signed-webhook ingress smoke script exercised through a temporary HTTPS tunnel
- PostgreSQL backup/restore drill with row-count verification
- Frontend TypeScript checks and production builds
- Manual Docker end-to-end verification of planning, approval, execution, and draft-PR creation
- `npm audit` clean at the time of writing

Still needed:

- Live multi-job suite execution against disposable HF/W&B resources
- Nightly evaluations against a real agent and an independent threat-model review
- Broader PostgreSQL-backed integration and connector contract coverage

Track task success, PR acceptance/rework, human interventions, time to reviewable result, cost per accepted result, and policy violations.

## 12. Principal risks and mitigations

| Risk | Mitigation |
|---|---|
| Scope expands into a full Linear/GitHub/W&B clone | Keep the two vertical slices as the gate |
| PyAgent local-trust behavior becomes a server vulnerability | Private API, runtime adapter, per-run containers, scoped credentials |
| Agents perform surprising writes | External policy, exact approvals, branch protections, audit logs |
| Long-running work is lost on deploys/disconnects | Durable run state, persisted events, startup recovery, reconciliation |
| Integration sync becomes a project of its own | Link/fetch on demand; sync only workflow-required fields |
| Prompt injection from repositories or external content | Treat content as untrusted; permissions independent of model output |
| Costs grow without useful outcomes | Budgets, iteration/time limits, model policies, cost-per-success metrics |
| Multi-agent complexity hides failures | Single-agent roles first; add delegation only with demonstrated need |

## 13. Explicitly deferred

- full Jira/Linear feature parity
- real-time multiplayer editing
- broad bidirectional GitHub Issues synchronization
- built-in chat/docs/wiki suites
- Gantt charts, time tracking, billing, and mobile apps
- autonomous merging or production deployment
- generalized agent swarms
- full W&B metric replication
- plugin marketplaces and arbitrary third-party tool execution
- sophisticated cross-project resource planning

## 14. Architecture decision records

- `docs/adr/0001-private-docker-topology.md`
- `docs/adr/0002-pyagent-runtime-boundary.md`
- `docs/adr/0003-agent-permissions-and-proposals.md`
- `docs/adr/0004-rustfs-artifact-storage.md`
- `docs/adr/0005-dual-local-oidc-auth.md`
- `docs/adr/0006-run-scoped-tool-gateway-and-executor.md`
- `docs/adr/0007-provider-connectors-and-model-profiles.md`
- `docs/adr/0008-approved-execution-and-draft-prs.md`
- `docs/adr/0009-pr-feedback-continuations.md`
- `docs/adr/0010-agent-egress-and-usage-budgets.md`
- `docs/adr/0011-experiment-job-execution.md`
- `docs/adr/0012-experiment-suites.md`

## 15. Definition of the next milestone

The next milestone is complete when:

> A user can run a repeatable experiment suite across several approved HF Jobs, compare W&B metrics and costs, and promote the best result into a deliverable—with every script, dataset/model revision, job, and approval auditable.
