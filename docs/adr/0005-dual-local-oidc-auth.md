# ADR 0005: Local and OIDC authentication

## Status
Accepted

## Decision

Support both admin-managed username/password accounts and OIDC single sign-on in the same workspace model.

Local passwords use Argon2id. Browser sessions use random 256-bit tokens stored only as SHA-256 hashes in PostgreSQL and delivered through HTTP-only SameSite=Lax cookies. Accounts lock temporarily after repeated failures. There is no open registration.

OIDC uses Authorization Code flow through Authlib. Email must be verified. Existing accounts link by email; optional auto-provisioning requires an explicit allowed-domain list. The first usable account can initialize an empty workspace as owner.

`AUTH_MODE=development` remains available only for tests and isolated local development.

## Consequences

- Teams can start with local accounts and add OIDC without changing workspace data.
- Session and user administration are application responsibilities.
- HTTPS and secure cookies are required for non-local deployment.
- MFA, passkeys, and advanced lifecycle policies can be delegated to the OIDC provider or added later.
