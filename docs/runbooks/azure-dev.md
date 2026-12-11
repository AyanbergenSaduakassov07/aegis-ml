# Azure dev environment (Container Apps)

Terraform for the first cloud demo lives in `infra/terraform/` (root: `envs/dev`). It is
**validate-only** until the user approves spend. Nothing here has been planned or applied
against a real subscription.

- Expected cost: **about $35/month** with defaults and the stack left idle, **up to about $80/month** worst case (worker CPU always "active" and the log cap hit every day). Default budget: $50, alert at 80% actual and 100% forecast.
- Everything billable sits in `rg-aegis-dev`, except the Container Apps managed resource group `ME_cae-aegis-dev` (load balancer + public IP), which the RG budget does **not** see.

## What gets created

| Module | Resources | Notes |
|---|---|---|
| `network` | VNet /16, `snet-aca` /23 delegated to `Microsoft.App/environments`, `snet-postgres` /28 delegated to `Microsoft.DBforPostgreSQL/flexibleServers`, private DNS zone `aegis-dev.private.postgres.database.azure.com` + VNet link | |
| `registry` | ACR Basic, admin user off, anonymous pull off | Basic has no private endpoint, so the registry stays public (Entra auth only) |
| `keyvault` | Key Vault standard, RBAC mode, purge protection off (dev), soft delete 7 days; deployer gets *Key Vault Secrets Officer* | public endpoint, RBAC-gated |
| `identity` | One user-assigned identity: *AcrPull* on the ACR, *Key Vault Secrets User* on the vault, *Storage Blob Data Contributor* on the artifact container only | |
| `postgres` | Flexible Server v17, `B_Standard_B1ms`, 32 GB, 7-day backups, no HA, no geo backup, `public_network_access_enabled = false`, database `aegis`; secret `aegis-database-url` in Key Vault | admin password is ephemeral + write-only, never in state |
| `storage` | StorageV2 Standard LRS Hot, TLS 1.2, shared keys **disabled**, no public blob access, 7-day soft delete, container `artifacts` | public endpoint, Entra auth only |
| `container_apps` | Log Analytics (30 days, 0.5 GB/day cap), workload-profiles environment (Consumption profile only) in `snet-aca`, one app per `apps` entry | image pull and Key Vault references both go through the managed identity |
| `envs/dev` | resource group, random 6-char name suffix, action group (email), RG budget | mandatory tags validated: `project`, `owner`, `cost-center`, `expires-on` |

App defaults in `terraform.tfvars.example`:

| App | Ingress | Replicas | Size | Probes |
|---|---|---|---|---|
| `api` | external, port 8000 | 0-2 | 0.5 vCPU / 1 GiB | HTTP `/healthz` |
| `worker` | none | 1-1 | 0.25 vCPU / 0.5 GiB | none (no port) |
| `model-<name>` (BentoML) | internal, port 3000 | 0-1 | 0.5 vCPU / 1 GiB | HTTP `/livez`, `/readyz` |

The API and worker get `AEGIS_DATABASE_URL` from a Key Vault reference. Every app gets
`AZURE_CLIENT_ID` (for `DefaultAzureCredential`), `AEGIS_ARTIFACT_BLOB_ENDPOINT` and
`AEGIS_ARTIFACT_CONTAINER`. The backend does not read the last two yet.

## Estimated monthly cost (West Europe, USD, pay-as-you-go)

Prices come from the public [Azure Retail Prices API](https://prices.azure.com/api/retail/prices),
queried 2026-12-11. The monthly figures assume 730 h. Rows marked **unverified** rest on an
assumption the API cannot confirm.

| Resource | Unit price | Monthly | Source |
|---|---|---|---|
| PostgreSQL B1ms compute | $0.0199/h | $14.53 | [pricing](https://azure.microsoft.com/pricing/details/postgresql/flexible-server/) |
| PostgreSQL storage 32 GB | $0.1369/GB-month | $4.38 | same; backups up to 100% of provisioned storage free (**unverified**) |
| ACR Basic | $0.1666/day | $5.07 | [pricing](https://azure.microsoft.com/pricing/details/container-registry/) |
| Container Apps worker (0.25 vCPU / 0.5 GiB, 24/7) | vCPU $0.000034/s active, $0.000004/s idle; memory $0.000004/GiB-s | $5.70 idle to $20.00 active | [pricing](https://azure.microsoft.com/pricing/details/container-apps/); net of the monthly free grant of 180k vCPU-s and 360k GiB-s per subscription (**unverified**). Whether a polling worker bills at the idle or the active rate is **unverified**. |
| Container Apps api + model at min 0 | same | about $0-3 (about 20 active h each) | same |
| Container Apps environment (Consumption profile only) | no fixed fee | $0 | the dedicated-plan management fee applies only with dedicated profiles (**unverified**) |
| Public IP in `ME_` RG | $0.005/h | $3.65 | [pricing](https://azure.microsoft.com/pricing/details/ip-addresses/); that the environment creates one is **unverified** |
| Log Analytics ingestion | $2.99/GB | $0-6 typical, about $30 at the daily cap | [pricing](https://azure.microsoft.com/pricing/details/monitor/); first 5 GB/month free per billing account (**unverified**) |
| Private DNS zone | $0.50/zone | $0.50 | [pricing](https://azure.microsoft.com/pricing/details/dns/) |
| Blob storage, Hot LRS | $0.0196/GB | < $0.10 for a few GB | [pricing](https://azure.microsoft.com/pricing/details/storage/blobs/) |
| Key Vault standard | $0.03/10k ops | < $0.05 | [pricing](https://azure.microsoft.com/pricing/details/key-vault/) |
| VNet, managed identity, budget, action group (email) | free | $0 | |
| **Total** | | **about $35 typical, about $80 worst case** | |

Cost levers, biggest first:
1. Destroy the whole stack between demos. Nothing is precious except the Postgres data (see below).
2. `az postgres flexible-server stop` stops compute billing (storage still bills). Azure restarts the server after 7 days.
3. `deploy_apps = false` + apply removes all Container Apps (the worker accounts for most of their cost).

## What requires user approval

Each step below creates, changes or deletes billable resources, or uses credentials. Agents
must not run any of them without the user's explicit go-ahead:
- `az login` / any Azure credential use, `terraform plan` against a real subscription (it reads the subscription), `terraform apply`, `terraform destroy`.
- `docker push` / `az acr build` to the registry.
- Raising `budget_amount`, Postgres SKU or storage, `max_replicas`, `log_daily_quota_gb`; enabling purge protection (makes names unrecoverable for the retention period).
- Moving state to a remote backend (creates a storage account).

Agents may run `infra/terraform/validate.sh` (fmt check, `init -backend=false`, `validate`, offline `terraform test` with mocked providers). It needs no credentials and creates nothing.

## Procedure

Prerequisites: Terraform >= 1.11 (ephemeral values, write-only arguments), Azure CLI, Docker. The deploying principal needs *Owner* (or *Contributor* + *User Access Administrator*) on the subscription, because the stack creates role assignments.

```bash
cd infra/terraform/envs/dev
cp terraform.tfvars.example terraform.tfvars    # fill subscription_id, owner, email, expires-on; gitignored
az login && az account set --subscription <id>  # USER APPROVAL

# Phase 1: infra only (deploy_apps = false). Container Apps would fail without images in ACR.
terraform init
terraform plan -out=tfplan                      # review: count resources, check names and SKUs
terraform apply tfplan                          # USER APPROVAL

# Push images with the exact tags set in terraform.tfvars (never :latest; the module rejects it)
ACR=$(terraform output -raw acr_login_server)
az acr login --name "${ACR%%.*}"
docker build --platform linux/amd64 -t "$ACR/aegis-api:0.1.0" <api context> && docker push "$ACR/aegis-api:0.1.0"
# ... worker and one image per model service

# Phase 2: apps
#   set deploy_apps = true in terraform.tfvars
terraform plan -out=tfplan && terraform apply tfplan   # USER APPROVAL
terraform output app_fqdns
```

Known first-apply snags:
- **403 writing `aegis-database-url`**: the deployer's *Secrets Officer* grant has not propagated yet (it can take a few minutes). Re-run `terraform apply`.
- **Container App revision fails to provision**: the image tag is missing from ACR, or the identity's *AcrPull* grant has not propagated. Push the image or wait, then re-apply.
- **Postgres zone**: Azure picks the zone. `lifecycle.ignore_changes = [zone]` stops it from showing as drift.

Rotate the DB password by bumping `db_password_version` and applying. Postgres and the Key
Vault secret update in the same run. Then restart the API and worker revisions so they read
the new secret. If the run fails between those two writes, the password and the secret drift
apart: bump the version again and re-apply.

## Destroy and cleanup checklist

```bash
cd infra/terraform/envs/dev
# Optional: keep data first. The DB is private, so run pg_dump from inside the VNet (e.g. `az containerapp exec` into the api).
terraform destroy                               # USER APPROVAL
```

Then verify that nothing is left billing:
- [ ] `az group show -n rg-aegis-dev` returns ResourceGroupNotFound.
- [ ] `az group show -n ME_cae-aegis-dev` returns ResourceGroupNotFound (Azure deletes it with the environment; check anyway).
- [ ] `az keyvault list-deleted` shows the vault, which purges itself after 7 days (the provider purges on destroy by default). Purge it now if you need the name back: `az keyvault purge -n <name>`.
- [ ] `az consumption budget list` no longer lists `budget-aegis-dev`.
- [ ] Cost Management shows no new charges for the `project=aegis-ml` tag the next day.
- [ ] Delete local `terraform.tfstate*` and `terraform.tfvars` if the stack is gone for good.

`expires-on` is only a tag: nothing enforces it. Check it when the budget alert fires.

## Design decisions

- **Container Apps instead of AKS.** It needs no cluster management fee or node pool, scales to zero, and supports managed identity plus Key Vault references. An `aks` module is deferred: an AKS stub has nothing worth validating until there is a Helm chart to deploy.
- **Workload-profiles environment, Consumption profile only.** This environment type is the one that needs the delegated subnet. Without a dedicated profile it should carry no fixed fee (unverified).
- **Plain `azurerm` resources, no Azure Verified Modules.** AVM versions checked on 2026-12-11:

  | AVM module | Latest | Why not used |
  |---|---|---|
  | `avm-res-network-virtualnetwork` | 0.23.0 | pre-1.0; azapi-based |
  | `avm-res-containerregistry-registry` | 0.9.0 | pre-1.0; requires `azurerm < 5.0` |
  | `avm-res-keyvault-vault` | 0.13.2 | pre-1.0; requires `azurerm < 5.0`, adds `random` and `time` |
  | `avm-res-dbforpostgresql-flexibleserver` | 0.3.0 | pre-1.0; requires `azurerm ~> 4.12` |
  | `avm-res-storage-storageaccount` | 0.11.0 | pre-1.0; azapi-based |
  | `avm-res-app-managedenvironment` | 0.6.0 | pre-1.0; azapi-based |
  | `avm-res-app-containerapp` | 0.10.0 | pre-1.0; azapi-based |
  | `avm-res-managedidentity-userassignedidentity` | 0.6.0 | pre-1.0; requires `azurerm < 5.0` |

  Every candidate is below 1.0, which by AVM's own versioning means the interface can still break. Four of them cap `azurerm` below 5.0, so they cannot share a root with the pinned `azurerm 5.16.0`. Each resource here is a handful of lines, so a wrapper module adds no value. Revisit once the AVM modules reach 1.x and support azurerm 5.
- **Pinned versions.** Terraform `>= 1.11.0` (validated with 1.17.3), `hashicorp/azurerm 5.16.0`, `hashicorp/random 3.9.1`. Provider hashes for `linux_amd64` and `darwin_arm64` are in `envs/dev/.terraform.lock.hcl`.
- **State.** Local for now. The state holds no DB password (write-only arguments) but does hold resource ids. Move it to an `azurerm` backend before a second person applies.
