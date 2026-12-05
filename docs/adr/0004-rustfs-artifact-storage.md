# ADR 0004: RustFS for artifact storage

## Status
Accepted

## Decision

Use RustFS as the S3-compatible artifact store for local and private-server deployments. Do not use MinIO.

Large artifacts, logs, generated scripts, patches, and reports belong in object storage. PostgreSQL stores metadata, references, and small structured payloads. Implementation plans and patches currently use PostgreSQL text/JSON fields; RustFS is provisioned for larger payloads and retention workflows.

The backend uses the S3 API with path-style addressing and an explicitly configured endpoint, so a different S3-compatible service can be substituted without changing domain logic.

## Consequences

- The Compose stack remains self-contained and S3-compatible.
- Default development credentials must be changed outside disposable environments.
- Artifact retention, encryption, and backup policies remain to be implemented.
- Moving large plan/patch payloads from PostgreSQL to RustFS is a future optimization.
