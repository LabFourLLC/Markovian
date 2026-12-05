# Changelog

## Unreleased

### Added

- Workspace-scoped projects, milestones, deliverables, issues, workflow states, and activity
- Drag-and-drop boards, issue detail pages, and issue deletion
- Local username/password and OIDC authentication with team roles
- Encrypted model-provider profiles for Hugging Face, OpenAI, Ollama, and custom endpoints
- Hugging Face organization billing through `X-HF-Bill-To`
- GitHub App manifest flow, repository discovery, project links, and optional webhooks
- Provider-neutral Git connector boundary
- Project Planner changesets with persistent proposals and approval
- Read-only implementation planning with editable Markdown artifacts
- Approved isolated execution with branch push and draft-PR creation
- Run-scoped MCP tool gateway and per-run Docker executor
- Durable runs, events, tool invocations, proposals, approvals, and artifacts
- RustFS S3-compatible artifact storage
- Operations, security, API, contribution, and architecture documentation

### Fixed

- Pending agent proposals are now discoverable after leaving the agent dock.
- Final run events are no longer missed due to a polling race.
- PyAgent profile updates no longer send the create-only `name` field.
- PyAgent profile headers are synchronized as a complete native `headers` mapping.
- GitHub App creation works without a public webhook URL; webhooks are disabled locally.
- Executor push uses an inline Git credential helper instead of a non-executable `/tmp` script.
- Execution diff capture includes newly created files.
- Deleted model profiles clear agent assignments.
- The Projects navigation item now opens a dedicated project list.

### Security

- Non-root isolated agent containers with read-only root filesystems and resource limits
- Run-scoped tool capabilities and independent policy enforcement
- Short-lived GitHub installation tokens for clone/push
- Backend-controlled branch push and draft-PR creation
- Human approval required for execution and external side effects
