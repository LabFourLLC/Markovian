# ADR 0010: Internal agent networks, egress allowlisting, and run budgets

## Status

Accepted for the private development preview.

## Context

Agent containers need model-provider and source-control access, but they must not reach the application database, executor, API, or arbitrary internet services. Long-running and external work also needs visible consumption limits before HF Jobs/W&B execution is introduced.

## Decision

- Attach isolated agent containers only to internal Docker networks:
  - `agent-egress` for the allowlisting proxy
  - `agent-tools` for the run-scoped tool gateway
- Do not attach agent containers to the main application network.
- Route model/provider HTTPS traffic through an HTTP CONNECT proxy with a configurable domain allowlist. Resolve and reject non-public addresses unless the exact host is explicitly allowed.
- Keep the executor as the only Docker-socket holder. The worker alone joins the agent egress network so it can drive the isolated runtime.
- Record per-LLM-call token usage in `run_usage_events` and aggregate it onto `agent_runs.usage`.
- Support optional per-run token and estimated-cost budgets. A value of `0` means unlimited.
- Treat cost estimates as informational unless input/output rates are configured.
- Apply retention to webhook payloads, run events, review feedback, and expired sessions.
- Use process-local rate limiting for the single-API deployment; a shared limiter is required before horizontal scaling.

## Consequences

Positive:

- Agents cannot directly resolve or connect to PostgreSQL, the API, or unrelated internal services.
- Arbitrary internet egress is denied by default.
- Usage and budget evidence is durable and visible in the Run Center.
- Operational drills and browser tests cover the critical private-beta paths.

Tradeoffs:

- Custom model providers may require explicit proxy allowlist entries.
- The proxy does not inspect TLS payloads or provide DLP.
- Budget checks happen after provider usage is reported and are therefore soft guardrails.
- Rate-limit state is per API process and resets on restart.

## Security notes

Debug model events may contain raw provider payloads. The worker consumes them for usage accounting but does not persist them as run events.
