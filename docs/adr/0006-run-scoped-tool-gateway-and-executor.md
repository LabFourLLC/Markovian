# ADR 0006: Run-scoped tool gateway and Docker executor

## Status
Accepted

## Decision

External agent tools are exposed through an internal MCP tool gateway. Each run receives a random capability token, stored only as a hash. The gateway resolves the token to a run, checks expiration and run state, enforces the agent's tool allowlist and approval policy, and records every invocation.

Coding-capable agents run in per-run Docker containers managed by a separate executor service. Only the executor has Docker socket access. Agent containers are non-root, use read-only root filesystems, drop capabilities, have resource limits, and receive a per-run workspace and PyAgent user directory.

The executor injects the run capability into PyAgent's MCP configuration. GitHub API operations and push credentials are handled by connector/executor services. Model-provider keys are synchronized into the runtime profile because PyAgent must call the provider directly.

## Consequences

- Tool permissions are independent of prompts and model behavior.
- A run cannot use another run's capability or workspace.
- The executor is a privileged infrastructure component and must remain private.
- Single-host Docker is the first target; the executor interface can later support Kubernetes or VM isolation.
- Network egress restrictions and a central model-provider gateway remain hardening work.
- Approved execution uses backend-controlled commit/push/draft-PR creation; the agent does not hold the push credential.
