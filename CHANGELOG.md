# Changelog

## Unreleased

### Added

- GitHub connection deletion and project deletion with dependent-record cleanup
- Structured project-plan review with expandable component details and direct inbox deep links
- Project status controls, milestone/deliverable editing, and in-project repository linking
- Clickable board cards with a drag overlay and target-column highlighting
- Grouped workspace navigation, project board/milestone/deliverable views, and issue editing
- Guided experiment and suite editors with hardware/volume support and advanced JSON fallback
- Project search/filtering, run context/agent filters, and a readable inbox with local read state
- Experiment suites with per-case parameter overrides, aggregate budgets, and idempotent retry
- Double-gated live experiment-suite smoke harness with JSON evidence and a deployment runbook
- Provider-independent agent evaluation harness with hidden acceptance tests and nightly scheduling guidance
- Connector failure-path coverage for HF/W&B outages and credential-safe provider errors
- Append-only approval history linked to promoted experiment results
- Immutable script, dataset, model, and Space revision resolution before approval
- Read-only repository volume mounts and job-scoped writable bucket output indexing
- Suite metric/cost comparison with explicit promotion to deliverables
- Hugging Face Jobs and W&B connectors with encrypted credentials
- Experiment specifications with GitHub or agent-authored inline scripts
- Backend-controlled script commits to agent branches and optional draft PRs
- Approved/budgeted HF Job submission with W&B run linkage and result artifacts
- External job reconciliation, logs, metrics, retry, and cancellation
- Live HF Jobs + W&B experiment verification with agent-authored script commit
- Playwright browser coverage for planning, execution, PR feedback, Run Center, and Inbox
- Internal agent-only Docker networks and an allowlisting egress proxy
- Per-run token/cost accounting and optional budget guards
- Process-local API/auth/webhook rate limiting and configurable retention jobs
- Signed-webhook ingress smoke test and non-destructive backup/restore drill
- Configurable PyAgent tool-loop limits with an unlimited default (`max_iterations: -1`)
- Workspace-scoped projects, milestones, deliverables, issues, workflow states, and activity
- Drag-and-drop boards, issue detail pages, and issue deletion
- Local username/password and OIDC authentication with team roles
- Encrypted model-provider profiles for Hugging Face, OpenAI, Ollama, and custom endpoints
- Hugging Face organization billing through `X-HF-Bill-To`
- GitHub App manifest flow, repository discovery, project links, and optional webhooks
- Provider-neutral Git connector boundary
- Project Planner changesets with persistent proposals and approval
- Read-only implementation planning with editable Markdown artifacts
- Approved isolated execution with branch push and idempotent draft-PR creation
- PR/check synchronization, review feedback, and approval-bound same-branch continuations
- Run Center with cursor pagination, SSE replay, tool/artifact inspection, cancellation, and retry
- Actionable Inbox for approvals, failures, feedback, and completed execution
- Run-scoped MCP tool gateway and per-run Docker executor
- Durable runs, events, tool invocations, proposals, approvals, and artifacts
- RustFS S3-compatible artifact storage
- Operations, security, API, contribution, and architecture documentation

### Fixed

- API rate limiting is session-scoped so proxied browser users do not share one IP bucket
- Tool-invocation audit now accepts list-valued tool results instead of returning a 500
- Read-only session checks no longer consume the strict login rate limit
- Transient auth/rate-limit failures no longer render as a logout or missing auth configuration
- Overview no longer renders every project in one unbounded grid
- GitHub App manifest state is now included in the form-action query string so it survives the GitHub login redirect.
- GitHub App manifests no longer request the unsupported `installation_repositories` default event, which GitHub rejected during app creation.
- Concurrent suite, experiment, and retry submissions are serialized before provider calls to prevent duplicate jobs.
- Known HF, W&B, and GitHub credential values are redacted from persisted submission errors.
- Agent tmpfs mounts now enforce the documented `noexec`, `nosuid`, and `nodev` restrictions.
- Egress policy rejects multicast and NAT64 addresses that embed non-public IPv4 destinations.
- Actual provider-billed cost remains unknown instead of being populated from the hardware estimate.
- Same-name experiment jobs no longer overwrite each other's result artifacts.
- Experimental retries execute the original stored spec snapshot even if the artifact is edited later.
- Pending agent proposals are now discoverable after leaving the agent dock.
- Final run events are no longer missed due to a polling race.
- PyAgent profile updates no longer send the create-only `name` field.
- PyAgent profile headers are synchronized as a complete native `headers` mapping.
- GitHub App creation works without a public webhook URL; webhooks are disabled locally.
- Executor push uses an inline Git credential helper instead of a non-executable `/tmp` script.
- Execution diff capture includes newly created files.
- Cancelled runs now receive terminal events and actively stop their executor container.
- Execution plans are revalidated and content-hash checked before work begins.
- Webhook signatures are verified before duplicate handling, and processing is idempotent.
- Repository discovery refreshes installation tokens after GitHub App repository-access changes.
- Private-repository clones no longer rely on an executable helper in the executor's noexec `/tmp`.
- Executor startup failures no longer deadlock the worker while recording the failed run.
- Retry/continuation run events no longer collide on sequence 1.
- Same-branch continuation checks out the fetched `FETCH_HEAD` after resuming a PR branch.
- Raw provider debug payloads are consumed for usage accounting but are not persisted.
- W&B metrics now fall back to run history and use the provider-returned run URL.
- Deleted model profiles clear agent assignments.
- The Projects navigation item now opens a dedicated project list.

### Security

- Regression coverage for allowlisted private-address denial, link-local metadata, multicast, NAT64, executor isolation, and provider-error redaction
- Non-root isolated agent containers with read-only root filesystems and resource limits
- Run-scoped tool capabilities and independent policy enforcement
- Short-lived GitHub installation tokens for clone/push
- Backend-controlled branch push and draft-PR creation
- Human approval required for execution and external side effects
