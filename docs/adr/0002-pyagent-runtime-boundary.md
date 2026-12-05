# ADR 0002: PyAgent runtime boundary

## Status
Accepted

## Decision

Treat PyAgent as an execution runtime behind an application-owned `AgentRuntime` interface. The application persists runs, events, proposals, approvals, and external references independently.

The browser never connects to PyAgent. The worker consumes PyAgent SSE events, normalizes them into application `RunEvent` records, and stores final messages/response data.

PyAgent agent definitions are synchronized from application definitions before execution. Tool allowlists are compared and updated so stale runtime-side permissions cannot silently survive an application policy change.

## Consequences

- PyAgent can be replaced or upgraded without changing the work-graph API.
- A browser disconnect does not erase run state.
- PyAgent's local-trust HTTP server must remain private.
- Coding execution now uses per-run containers managed by the executor; the shared PyAgent service is limited to planning workflows.
- Model profiles are synchronized into PyAgent at run time, including isolated runtimes.
