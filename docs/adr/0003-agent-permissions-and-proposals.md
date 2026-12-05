# ADR 0003: Agent permissions and structured proposals

## Status
Accepted

## Decision

Every agent role has an explicit allowlist of application capabilities. Tool names are validated against a central registry; prompts are not a permission boundary.

Agents do not write directly to work-graph tables. Planning agents return a structured changeset. The backend validates operation types, limits, references, and workspace/project scope. A human decision applies or rejects the proposal transactionally.

External writes use the same model: exact proposed action, independent policy check, approval where required, idempotent execution, and audit evidence. Approved implementation plans authorize isolated execution; the backend performs branch push and draft-PR creation directly and records the resulting artifacts.

## Consequences

- A planner cannot apply its own proposal.
- Reviewers can be restricted to read-only tools.
- Approval records identify what was accepted.
- New tools must be added to the registry and explicitly granted to roles.
- Execution runs must reference an approved plan artifact; editing that plan resets approval.
