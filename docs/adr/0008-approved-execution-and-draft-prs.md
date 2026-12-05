# ADR 0008: Approved execution and draft pull requests

## Status
Accepted

## Decision

Separate implementation planning from execution.

A planning run produces an `implementation_plan` artifact. The artifact starts in `draft`; a human may approve or reject it. Editing the plan resets it to `draft`. Execution runs must reference an approved plan artifact.

The execution run receives the approved plan in its context and works in an isolated branch/workspace. The agent may edit files and run tests, but it does not hold push credentials and is instructed not to commit, push, or open a PR.

After the agent finishes, the control center:

1. Captures the diff and execution summary.
2. Stages and commits any remaining changes.
3. Pushes the agent branch using a short-lived installation token.
4. Opens a draft pull request through the provider connector.
5. Stores patch, summary, and PR artifacts linked to the issue and run.

The backend performs these steps directly rather than delegating them to model tool calls. This keeps branch naming, commit behavior, PR creation, and audit records deterministic.

## Consequences

- Execution is always tied to an exact approved plan.
- The agent cannot merge or push to protected branches.
- Draft PR creation is an application action with a clear audit trail.
- Push credentials are short-lived and used only by the executor.
- A failure after push but before PR creation can leave an external branch; reconciliation and idempotent retry are required hardening work.
