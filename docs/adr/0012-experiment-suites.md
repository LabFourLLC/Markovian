# ADR 0012: Repeatable experiment suites and result promotion

## Status

Accepted; implemented with deterministic backend and browser coverage. A double-gated live smoke harness and runbook are available; live multi-job validation remains a deployment check.

## Context

A single experiment job is useful, but model and parameter selection requires running related cases repeatably, comparing evidence, and preserving the provenance of the selected result. Mutable Git refs, dataset/model branches, and bucket outputs make an approved name insufficient for reproducibility. Provider hardware estimates are not provider-billed costs.

## Decision

- Represent a suite as an approvable `experiment_suite` artifact containing a shared experiment spec, explicit cases, comparison metric/direction, and an aggregate budget.
- Derive each case deterministically from the shared spec. Persist case key/parameters and the exact derived spec snapshot on its `ExternalJob`.
- Resolve GitHub script refs and model/dataset/Space volume revisions while approving the suite, before the approved JSON is stored. Submission uses those immutable revisions.
- Mount model, dataset, and Space inputs read-only. Writable outputs must be bucket volumes and are isolated under a job-specific prefix.
- Submit missing cases idempotently. Keep successful cases untouched and only retry terminal non-successful cases when explicitly requested. Count existing attempts plus retries against the approved aggregate budget. Serialize submission/retry transactions with row locks so concurrent requests observe existing jobs before calling the provider.
- Compare W&B summary metrics, resource metrics, duration, and estimated costs. Determine the best completed case using the suite's configured metric direction.
- Promote a completed result through an explicit human action. The promoted artifact identifies the suite, job/spec hash, case parameters, script commit, volume revisions, metrics, cost evidence, and the approval event for that job's suite revision; it is linked to a deliverable plus an activity event.
- Append artifact decisions to `approval_history`, preserving actor, timestamp, note, content hash, and spec hash across later edits.
- Store result artifacts by external job identity so same-name jobs cannot overwrite one another.
- Keep actual provider-billed cost nullable until a billing source exists. Do not copy hardware estimates into actual cost.

## Consequences

Positive:

- A suite approval authorizes a bounded, reviewable set of jobs and all later retries.
- Re-running a suite from its stored definitions produces comparable, auditable evidence.
- Promotion turns provider output into a first-class deliverable input without losing provenance.
- Result identity is stable even when multiple cases share a display name.

Tradeoffs:

- Suites currently use one shared source/volume definition; cases vary environment, command, hardware, and timeout.
- Output bucket contents remain mutable provider-side data and must be validated before reuse.
- Provider billing reconciliation is still pending, so comparisons use estimated spend.
- The worker remains single-process; provider jobs run concurrently, but suite submission and reconciliation are not horizontally scaled.

## Security notes

- A double-gated manual smoke harness exercises real HF/W&B resources and writes credential-free JSON evidence; it is never part of the default test suite.
- Approval and submission remain separate explicit actions.
- Volume mount paths are validated to avoid the cloned `/workspace` and sensitive system directories.
- Repository volume inputs are forced read-only; output mode is restricted to buckets.
- Provider credentials stay encrypted and are never placed in suite JSON or tool-call arguments.
- Dataset, model, and output content is untrusted input even when its revision is immutably identified.