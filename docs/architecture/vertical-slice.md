# Phase 1 vertical slice

```
member: POST training-runs ─► MLflow run + registered version (skops) ─► ModelVersion(artifact_digest)
member: POST evaluations   ─► download, re-digest, score, gates (min_accuracy, baseline_regression) ─► Evaluation
member: POST releases      ─► gates passed + current policy ─► immutable Release(manifest, manifest_digest)
approver: POST approvals   ─► role + separation of duties ─► Approval(release, env, manifest_digest, policy_version)
member: POST deployments   ─► verify (approval, manifest digest, policy, artifact digest of fresh download)
                           ─► tx1 desired state + revision ─► provider.apply (no DB lock) ─► tx2 fenced on revision
any:  POST .../predict     ─► gateway ─► BentoML process on 127.0.0.1
```

## Invariants (tested in `backend/tests/`)
| Invariant | Enforced by | Test |
|---|---|---|
| Degraded model cannot be released | gates + `deny()` audit | `test_degraded_model_is_rejected_and_denial_audited` |
| Approval binds one manifest + policy version | verify_deployable | `test_policy_change_invalidates_existing_approval` |
| Creator cannot approve own release | approve_release | `test_approval_requires_role_and_separation_of_duties` |
| Served bytes equal approved bytes | directory_digest at deploy | `test_tampered_artifact_blocks_deployment` |
| Cross-tenant = 404 | `get_owned` + composite FKs | `test_cross_tenant_*`, `test_database_rejects_cross_org_child_rows` |
| Releases/approvals immutable, audit append-only | Postgres triggers | `test_release_and_audit_rows_are_immutable_in_database` |
| Duplicate deploy converges, rollout is ready-before-kill, rollback re-verifies | deploy_release + provider | `test_deploy_predict_duplicate_rollout_and_rollback` (slow) |

## Provider contract (`providers/base.py`)
`apply(spec)` is idempotent and deterministic in name (`aegis-<deployment>-<manifest digest>`); `observe(ref)` reports readiness; `delete(ref)` is safe to repeat. Inference is a separate `InferenceClient` so the gateway never holds provider credentials.

## Deployment state
`Deployment` holds desired vs observed release, status `pending|ready|failed`, and a monotonically increasing `revision`. A provider result is written only if the revision is still the one this request created; otherwise the revision is marked `superseded`.
