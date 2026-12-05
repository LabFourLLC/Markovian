# ADR 0011: Experiment job execution and script provenance

## Status

Accepted and verified end to end against Hugging Face Jobs and W&B.

## Context

The data-science vertical slice needs to run reproducible jobs on external compute without giving an agent direct access to provider credentials or unreviewed spending. Experiments must be able to use an existing GitHub script or an agent-authored script committed to a branch.

## Decision

- Store HF Jobs and W&B credentials as encrypted `IntegrationConnection` secrets.
- Represent an experiment as a versioned `experiment_spec` artifact. Editing resets approval; submission requires an approved spec.
- Support two script sources:
  - `github`: an existing script path and Git ref in a linked repository.
  - `inline`: agent/user-authored code stored in the spec. When commit is enabled, the backend commits it to an agent branch and optional draft PR before submission.
- Resolve GitHub scripts to a concrete commit SHA and run jobs from that immutable revision.
- Store external job state in `ExternalJob`, including spec snapshot/hash, script provenance, budget estimate, W&B linkage, logs, metrics, and result summary.
- Submit HF Jobs through `huggingface_hub` with encrypted secret environment variables:
  - `GITHUB_TOKEN` only for private repository clones
  - `WANDB_API_KEY` for W&B tracking
  - `HF_TOKEN`/`HUGGING_FACE_HUB_TOKEN` only when requested
- Never place secret values in specs, run events, tool-invocation arguments, or job commands. Commands reference environment variable names only.
- Use deterministic W&B run IDs derived from the external job ID so results can be reconciled without scraping logs.
- Enforce hardware cost estimates against the approved budget before submission.
- Reconcile job status, logs, metrics, and W&B summaries in the worker; attach an `experiment_result` artifact to the issue.
- Require an explicit job submission action after spec approval. Agent tools can propose specs but cannot bypass approval.

## Consequences

Positive:

- Experiments are reproducible from a specification, commit SHA, and W&B run ID.
- Agent-authored scripts become normal reviewable Git commits.
- Provider credentials remain outside prompts, job commands, and run events.
- External jobs have durable state and evidence in the work graph.

Tradeoffs:

- HF Jobs run on provider infrastructure, outside the local executor's network sandbox.
- Cloning private repositories requires a short-lived GitHub token to be stored as an HF job secret.
- Budget checks are estimates based on hardware price and timeout, not provider billing guarantees.
- Live submission requires valid HF/W&B credentials and available provider quota.

## Security notes

The backend performs script commits and job submission. The model cannot invoke submission directly because the tool remains subject to external approval policy. Repository/script content is untrusted input and is never treated as authorization.
