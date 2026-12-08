# ADR 0007: Provider connectors and in-app model profiles

## Status
Accepted

## Decision

Use provider-specific connectors behind stable application interfaces for source control and model providers.

For Git, the GitHub App connector is first. It owns app-manifest creation, installation credentials, repository discovery, and webhook verification. `IntegrationConnection`, `ExternalResource`, and `ProjectResourceLink` store provider-neutral references. GitHub Enterprise is supported through configurable API/HTML base URLs. GitLab and Gitea can implement the same connector contract later.

MCP remains the agent-facing tool protocol, not the system of integration. External MCP servers may be added as optional tool sources, but first-party connectors remain responsible for credentials, webhooks, resource links, and audit policy.

Model providers are stored as workspace-scoped profiles with encrypted API keys. Hugging Face Inference Providers uses the OpenAI-compatible `https://router.huggingface.co/v1` endpoint and supports organization billing through the `X-HF-Bill-To` header. Profiles synchronize into PyAgent at run time and can be assigned per agent or selected as the workspace default. PyAgent create/update payloads differ: `name` is create-only and `headers` replaces the complete mapping on update.

A profile holds provider credentials and a default model. An agent assignment may also carry a `model_override`, which is synchronized as the PyAgent agent's `model` field. PyAgent applies that override on top of the assigned profile, so multiple agents can share one provider profile while using different models. This avoids duplicating credentials when, for example, planning and execution use different models.

## Consequences

- Users can configure models without editing container environment variables.
- GitHub App credentials and model keys never appear in API responses.
- Provider-specific behavior stays behind connector/profile boundaries.
- Webhooks are optional for local development; a public `PUBLIC_API_URL` and `GITHUB_WEBHOOKS_ENABLED=true` enable them.
