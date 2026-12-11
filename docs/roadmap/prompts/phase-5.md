# Phase 5 — Azure

Exit: a reviewed plan, then (with explicit approval) a dev environment on Azure Container Apps running the full lifecycle, with measured cost and a tested teardown. Read `docs/runbooks/azure-dev.md` and `infra/terraform/envs/dev/main.tf` before any prompt here.

### P5.1 Cloud prerequisites in code
- **Owner / branch:** integrator + B · `agent/cloud-prereqs` · **Needs:** P2.6, P3.1 · **Model:** Sonnet

```
Follow the standard preamble and finish. Read PROJECT_STATUS.md "Cloud prerequisites".
1. MLflow artifacts on Azure Blob via managed identity (DefaultAzureCredential) reading
   AEGIS_ARTIFACT_BLOB_ENDPOINT/CONTAINER; Azurite in compose for local tests.
2. Aegis digests computed after download from blob (no trust in blob metadata).
3. Dedicated Postgres roles: `aegis_migrator` (DDL) and `aegis_app` (DML only, no
   TRUNCATE/DDL); migrations run as migrator.
4. Terraform remote state backend (azurerm) config + bootstrap script, NOT executed.
5. Images pushed by CI to ACR are referenced by digest; apps' identities are AcrPull only.
Acceptance: lifecycle e2e passes against Azurite; aegis_app cannot ALTER/TRUNCATE (test).
```

### P5.2 AzureContainerAppsProvider
- **Owner / branch:** integrator · `agent/aca-provider` · **Needs:** P5.1 · **Model:** Opus

```
Follow the standard preamble and finish. Read providers/base.py and the k8s provider.
1. Provider using azure-mgmt-appcontainers: one Container App per deployment revision
   (deterministic names), image by digest, internal ingress only, managed identity,
   min replicas configurable (0 for cost), probes and limits from the manifest.
2. All calls idempotent (create_or_update with deterministic names); long-running
   operations polled with fencing checks between polls.
3. Tests with recorded fixtures/mocked SDK only — no Azure calls in this prompt.
Acceptance: contract tests shared with Local/Docker/K8s providers pass for ACA with mocks.
```

### P5.3 🔒 Reviewed plan and cost decision
- **Owner / branch:** B · `agent/azure-plan` · **Needs:** P5.1, P5.2 · **Model:** Opus

```
Follow the standard preamble and finish. Read docs/runbooks/azure-dev.md.
1. `./infra/terraform/validate.sh` and `terraform test` pass.
2. STOP and ask the user before running `terraform plan` against a real subscription (it
   needs credentials but creates nothing). With approval: plan to a file, `terraform show`
   it, and write docs/runbooks/azure-plan-review.md: every resource, SKU, region,
   public exposure, identity/role assignment, and an Infracost (or Azure pricing API)
   estimate with assumptions.
3. Present: monthly cost (typical / worst), what is public, how to tear down, and ask for
   an explicit apply decision. Do NOT apply.
```

### P5.4 🔒 Apply dev, smoke test, teardown
- **Owner / branch:** B · `agent/azure-apply` · **Needs:** P5.3 + user approval · **Model:** Opus

```
Follow the standard preamble and finish. Only run after the user approved the exact plan
file from P5.3 in this session.
1. Set an Azure budget alert first (part of the plan). Apply the approved plan file only.
2. Run the lifecycle smoke test against the deployed API (train → release → approve →
   deploy via AzureContainerAppsProvider → predict), plus cross-tenant and integrity tests.
3. Record real latencies and the actual cost after 24 h from Cost Management in
   docs/runbooks/azure-dev.md (measured section).
4. Ask the user whether to keep or destroy; on destroy, run `terraform destroy`, confirm
   nothing billable remains (resource group list), record it.
Acceptance scenarios proven: complete lifecycle on Azure; reproducible infrastructure.
```

### P5.5 AKS advanced profile (plan-only)
- **Owner / branch:** B · `agent/aks` · **Needs:** P3.4 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Terraform module `aks` (system pool small, workload identity, Azure CNI overlay,
   Key Vault CSI, ACR attach) behind `enable_aks = false` by default.
2. Helm chart values for AKS; KubernetesProvider unchanged.
3. validate + mocked terraform tests only. Cost estimate in the runbook. No plan/apply
   without a separate 🔒 approval.
```

### P5.6 Phase 5 review gate
- **Owner / branch:** F · `agent/review-phase-5` · **Needs:** P5.1–P5.5 · **Model:** Opus
- Run the review gate prompt with N = 5, plus `security-reviewer` on identities, role assignments, public endpoints and secrets.
