# ADR 0001: Private Docker topology

## Status
Accepted

## Decision

Run the first version as a private small-team Docker Compose deployment with separate `web`, `api`, `worker`, `pyagent`, `tool-gateway`, `executor`, `postgres`, and `rustfs` services.

Only the web UI, API, and RustFS administration console are published, and only on loopback by default. PyAgent and PostgreSQL remain on the private Compose network.

The backend starts as a modular monolith with a separate worker entrypoint. Workspace-scoped records preserve a path to stronger isolation later without requiring premature microservices.

## Consequences

- Local and private-server deployments use the same topology.
- PyAgent is not a browser-facing service.
- The first worker uses single-process recovery semantics; multi-worker leasing is deferred.
- Local and OIDC authentication now protect the application; `AUTH_MODE=development` remains test-only.
- The executor is the only service with Docker socket access and must remain private.
