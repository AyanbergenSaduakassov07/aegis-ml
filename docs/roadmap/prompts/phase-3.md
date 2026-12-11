# Phase 3 — containers and Kubernetes

Exit: every release carries an image digest; CI builds multi-arch images; k3d runs Aegis via Helm; `KubernetesProvider` deploys with probes and limits and rolls back; a Kubernetes API outage mid-deploy converges.

### P3.1 Model images with digests in the manifest
- **Owner / branch:** integrator · `agent/model-images` · **Needs:** P1.2, P2.2 · **Model:** Opus

```
Follow the standard preamble and finish. Read backend/src/aegis/serving/service.py,
providers/local_bento.py, services/releases.py (build_manifest, verify_deployable).
1. New op `release.build_image`: bentoml build from the verified model → containerize
   (arm64 locally; buildx multi-arch in CI) → push to a local registry
   (registry:2 in compose `core`, k3d registry in Phase 3.3) → record the image digest.
2. Releases reference `serving.image = <repo>@sha256:...`; a release cannot be approved
   until its image exists. Changing the image = new release (immutability holds).
3. Deploy verifies the registry digest matches the manifest before running anything.
4. `DockerProvider` (local) runs the image with no Docker socket mount, non-root,
   read-only rootfs, memory/CPU limits; LocalBentoProvider stays for native dev.
Acceptance: tampered tag (same tag, different digest) → deploy refused and audited;
lifecycle e2e passes on DockerProvider; image build is idempotent per release.
```

### P3.2 CI pipeline
- **Owner / branch:** B · `agent/ci` · **Needs:** P3.1 for image jobs · **Model:** Sonnet

```
Follow the standard preamble and finish. Read AGENTS.md commands and backend/pyproject.toml.
GitHub Actions (pin every action by commit SHA):
1. backend: uv sync --frozen, ruff, pyright, pytest with a postgres:17 service container
   (fast suite on PRs; slow + chaos nightly).
2. frontend: pnpm install --frozen-lockfile, typecheck, lint, build, Playwright against
   the compose `mvp` profile.
3. terraform: fmt -check, validate, `terraform test` (mocked providers), tflint.
4. images: buildx multi-arch (linux/arm64, linux/amd64) for api/worker; Trivy scan
   failing on HIGH/CRITICAL fixable; Syft SBOM uploaded as an artifact.
5. gitleaks on every push; dependabot/renovate for uv, pnpm, actions, terraform.
Minimal permissions (`permissions: contents: read` by default). No cloud credentials in
CI yet. Acceptance: a PR run is green; a seeded secret makes gitleaks fail (then remove).
```

### P3.3 k3d profile and Helm chart
- **Owner / branch:** B · `agent/helm` · **Needs:** P2.6, P3.1 · **Model:** Sonnet

```
Follow the standard preamble and finish. Read compose.yml profiles and the Dockerfiles
from P2.6.
1. `infra/k3d/cluster.yaml` (1 server, local registry, port mapping, memory caps fitting
   16 GB with nothing else running) and `make k3d-up / k3d-down`.
2. Helm chart `infra/helm/aegis`: api, worker, mlflow, postgres (dev only; values allow an
   external DB), redis; ServiceAccounts per component with automountServiceAccountToken
   false except the worker; resources, liveness/readiness probes, PodDisruptionBudget.
3. Alembic migration as a pre-install/pre-upgrade Job.
4. `helm lint`, `helm template | kubeconform`, and a chart-testing install in CI on kind.
Acceptance: fresh k3d → helm install → lifecycle e2e (still LocalBento/Docker serving is
fine here) passes; `helm upgrade` with a new migration applies it once; record real
`kubectl top` memory in docs/runbooks/k3d.md.
```

### P3.4 KubernetesProvider
- **Owner / branch:** integrator · `agent/k8s-provider` · **Needs:** P3.3 · **Model:** Opus

```
Follow the standard preamble and finish. Read providers/base.py contract and P2.4's
deterministic naming.
1. `KubernetesProvider` (official kubernetes client): per deployment revision a
   Deployment + Service named deterministically, labels carry org/project/release/revision,
   image pinned by digest, server-side apply with a field manager, idempotent.
2. RBAC: the worker's ServiceAccount gets a namespaced Role limited to
   deployments/services/pods (get/list/watch/create/patch/delete) in tenant namespaces
   `aegis-<org-slug>`; no ClusterRole, no secrets access. The API pod has no k8s rights.
3. observe(): readiness from Deployment status; endpoint = in-cluster Service URL; gateway
   reaches it inside the cluster.
4. ADR 0004: namespace-per-org isolation and why not cluster-admin.
Acceptance (real k3d): deploy → ready → predict through gateway; worker SA cannot read
Secrets or touch another namespace (kubectl auth can-i assertions in tests).
```

### P3.5 Rollout, rollback and API interruption on Kubernetes
- **Owner / branch:** integrator · `agent/k8s-rollback` · **Needs:** P3.4 · **Model:** Opus

```
Follow the standard preamble and finish. Read the deploy handler and reconcile handler.
1. Rollout: new revision becomes ready before the old one is deleted (fenced delete of the
   superseded revision); failed readiness within timeout → revision failed, previous
   stays serving, audited.
2. Rollback = new desired revision pointing at the previous approved release (no special
   path); test through the API.
3. Resource limits and probes come from the release manifest's serving config.
4. Chaos test: block the Kubernetes API mid-apply (stop the k3d server container or
   iptables drop from a test helper), then restore → reconcile converges, no duplicate
   Deployments, no orphaned ReplicaSets.
Acceptance scenarios proven: successful rollback (k8s), Kubernetes API interruption.
```

### P3.6 Network and pod security
- **Owner / branch:** B · `agent/k8s-hardening` · **Needs:** P3.4 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Pod Security Admission `restricted` on aegis and tenant namespaces; every pod runs
   non-root, read-only rootfs, drop ALL caps, seccomp RuntimeDefault.
2. NetworkPolicies: default deny; model pods accept only from the gateway; only the
   worker reaches the k8s API; egress from model pods denied.
3. Confirm no hostPath, no Docker socket, no privileged pods anywhere (a test greps the
   rendered chart and live cluster).
Acceptance: a test pod in a tenant namespace cannot reach another tenant's model or the
Postgres service; documented in docs/security/threat-model.md.
```

### P3.7 Phase 3 review gate
- **Owner / branch:** F · `agent/review-phase-3` · **Needs:** P3.1–P3.6 · **Model:** Opus
- Run the review gate prompt with N = 3, plus `security-reviewer` on RBAC, NetworkPolicies and image verification.
