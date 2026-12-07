# Security Model

## Scope

This document describes the current private-server preview. It is not a claim of production or multi-tenant readiness.

## Assets

- Source code and repository contents
- GitHub App private keys and installation tokens
- Model-provider API keys and Hugging Face tokens
- User sessions and password hashes
- Project, issue, plan, run, and audit data
- Agent workspaces and generated artifacts
- Docker host control through the executor

## Trust boundaries

### Browser to application

- The browser talks only to the Next.js/FastAPI application.
- Authenticated mode uses HTTP-only SameSite=Lax session cookies.
- Passwords use Argon2id; session tokens are stored only as SHA-256 hashes.
- OIDC uses Authorization Code flow with verified email and optional domain restrictions.

### Application to agent runtime

- PyAgent is private and never browser-facing.
- The application owns run state, policy, approvals, and audit records.
- PyAgent definitions and model profiles are synchronized by the backend.

### Agent runtime to tools

- Each run receives a random capability token stored only as a hash.
- The tool gateway resolves the token to a run, checks expiry/state, enforces the tool allowlist and approval policy, and records invocations.
- Tool permissions are independent of prompts and model output.

### Executor to Docker host

- The executor is the only service with Docker socket access and runs as root in the Compose file.
- Agent containers run as non-root with read-only root filesystems, dropped capabilities, and CPU/memory/PID limits.
- Agent containers receive per-run workspaces and PyAgent user directories.

## Credential handling

- Model-provider keys and GitHub App secrets are encrypted with a key derived from `SECRET_KEY`.
- API responses never return model API keys or GitHub private keys.
- GitHub push uses short-lived installation tokens through the executor; the agent does not hold the push credential.
- The runtime must receive model-provider credentials to call the provider directly.
- HF Jobs and W&B credentials are encrypted in `IntegrationConnection` records and injected into jobs as provider-side secrets.
- Known credential values are redacted from persisted HF submission errors before job or tool-invocation records are written.
- Private repository clones receive a short-lived GitHub installation token as a job secret. Commands reference `GITHUB_TOKEN` by name and never contain the token value.
- Experiment spec snapshots, tool invocations, and run events record secret names only, never secret values.
- Secrets must not be placed in prompts, run events, tool arguments, or logs.

## External content and prompt injection

Repository files, issues, PR comments, review comments, check output, dataset content, web pages, and tool output are untrusted. They may contain instructions intended to manipulate an agent. Permissions must therefore be enforced outside the model:

- Signed webhooks are persisted and processed asynchronously. They update synchronized state but never start agent runs.
- Review continuation requires a separate human approval bound to selected feedback, the existing approved plan, and the tracked PR branch.

- tool allowlists and run capabilities
- approval policies
- workspace/repository scoping
- branch protections
- backend-controlled push and PR creation

## Agent network egress

- Agent containers attach only to internal Docker networks (`agent-egress` and `agent-tools`) without a default external route.
- The tool gateway is reachable only through the internal tool network.
- Agent `/tmp` and PyAgent data tmpfs mounts are `noexec`, `nosuid`, and `nodev`.
- Model/provider HTTPS access goes through an allowlisting HTTP CONNECT proxy. Private/non-public resolved addresses, multicast destinations, and NAT64 addresses embedding non-public IPv4 targets are denied unless the host is explicitly listed in `AGENT_EGRESS_ALLOW_PRIVATE_HOSTS`.
- Add custom model-provider domains to `AGENT_EGRESS_ALLOWED_DOMAINS`; keep the list minimal.
- HF Jobs execute on provider infrastructure outside the local agent sandbox. Scripts, budgets, volume sources, and repository scope must be reviewed before approval.

## Current limitations

- Single-worker recovery semantics; no multi-worker leases or HA.
- The egress proxy is a domain allowlist, not a full TLS-inspection or data-loss-prevention system.
- Rate limiting is process-local and session-scoped and should move to a shared store before multi-worker deployment.
- No central model-provider gateway; provider keys reach the runtime.
- Plan/patch content currently lives in PostgreSQL; RustFS holds the artifact-storage role for larger payloads.
- PR/check reconciliation and review-feedback continuation are verified against a live private repository; broader connector contract coverage remains.
- Continuation pushes use the existing agent branch without force and refuse a closed/merged PR.
- Agent tool loops are unlimited by default. The run timeout, cancellation, and executor cleanup are the outer bounds; set a positive per-agent `max_iterations` when a finite loop limit is required.
- HF Jobs and W&B connectors are verified end to end; continue testing against disposable provider resources.
- Dataset/model volume mounts are read-only and resolved to immutable revisions before approval. Output buckets are writable only at job-specific prefixes; bucket contents remain mutable provider-side data.
- Uploading outputs, models, or datasets does not make them trusted input. Scan and validate promoted artifacts before using them in later training or deployment.
- Hardware costs remain estimates until a provider-billing reconciliation source exists.
- No third-party security audit or penetration test.

## Production checklist

Before exposing beyond a trusted private network:

1. Set `AUTH_MODE=authenticated` and use HTTPS with `SESSION_COOKIE_SECURE=true`.
2. Replace all default secrets, database credentials, RustFS credentials, and executor secrets.
3. Restrict network access to the web/API entrypoints; keep PyAgent, gateway, executor, and PostgreSQL private.
4. Put the executor on a dedicated host or VM where possible; treat Docker socket access as root-equivalent.
5. Verify the internal agent networks and egress allowlist; add only required provider domains.
6. Configure encrypted backups and run `make backup-drill` regularly.
7. Tune rate limits/retention and add centralized log monitoring.
8. Review GitHub App permissions and restrict installations to required repositories.
9. Use OIDC/MFA where appropriate.
10. Complete threat modeling, tenant-isolation tests, and sandbox/egress tests.
