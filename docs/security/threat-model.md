# Threat model (Phase 1)

Assets: approved release integrity, tenant data separation, audit trail, API keys, serving hosts.

| Threat | Control now | Gap / phase |
|---|---|---|
| Tenant A reads/modifies tenant B | org filter in service layer, composite FKs, 404 not 403 | Postgres RLS as third layer (Phase 6) |
| Deploying bytes nobody approved | sha256 of fresh artifact download vs manifest at deploy | Artifact signing (cosign/in-toto) Phase 4 |
| Approval reused after rules change | approval binds manifest digest + policy version | Policy-as-code versioning Phase 4 |
| Self-approval | separation of duties check, audited denial | — |
| Tampering with history | DB triggers block UPDATE/DELETE on releases, approvals, audit | Superuser/TRUNCATE can bypass; external log sink Phase 5 |
| Malicious model artifact (pickle RCE) | skops serialization | Serving runs as host user, no sandbox: container isolation Phase 3 |
| Stolen API key | SHA-256 hashed at rest, bearer only | Expiry, rotation, OIDC (Phase 6); no rate limit yet |
| LLM gateway supply chain | LiteLLM not imported (2026 compromises) | Phase 5 |
| Privileged infra creds exposed to users | none exist; no Docker socket or cluster-admin exposed | Keep provider creds in worker only |
