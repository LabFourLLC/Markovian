# ADR 0009: PR feedback synchronization and approval-bound continuations

## Status

Accepted for the private development preview.

## Context

The approved execution slice creates a draft PR, but a draft PR is not the end of supervised delivery. Review comments, requested changes, and CI failures must return to the same issue and agent branch without giving webhooks or external content authority to start work.

GitHub webhooks are optional in local installations. Synchronization must therefore work with manual or periodic reconciliation as well as signed webhook delivery.

## Decision

- Store normalized pull requests, check runs, and review feedback in PostgreSQL.
- Persist signed webhook deliveries before processing and handle them asynchronously and idempotently in the worker.
- Reconcile open PRs manually and periodically so correctness does not depend on public ingress.
- Treat the normalized PR record and provider state as authoritative for branch, state, merge status, and head SHA; artifact metadata remains a compatibility/display representation.
- Never create an agent run directly from a webhook.
- Model feedback work as a `revise` run linked to the PR, originating run, approved implementation plan, and selected feedback.
- Require a separate `continuation_plan` approval. Approval queues the run; rejection cancels it.
- Bind execution to a server-derived branch. The executor fetches the existing branch and pushes without force.
- Refuse continuation for a closed or merged PR and revalidate state immediately before push.
- Snapshot approved plan content and verify its hash before execution.
- Keep merge and protected-branch operations denied.

## Consequences

Positive:

- Review feedback and checks become durable, auditable work evidence.
- Local installations remain functional without webhook ingress.
- Duplicate or out-of-order webhook deliveries are safe.
- The same PR and branch can be updated without duplicate PR creation.
- Human approval remains separate from untrusted review/check content.

Tradeoffs:

- Additional provider reads are required to reconcile reviews and checks.
- Webhook processing introduces eventual rather than immediate consistency.
- Existing GitHub App installations may need to approve new review event subscriptions.
- Live provider behavior still needs contract and end-to-end verification beyond the fake-connector test suite.

## Security notes

Review comments, PR bodies, check output, and repository content are untrusted prompt-injection input. They are stored as bounded evidence and never as authorization. Workspace scoping, capability tokens, approval policy, branch validation, and backend-controlled push/PR operations remain outside the model.
