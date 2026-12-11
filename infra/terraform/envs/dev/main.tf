# AEGIS ML dev environment on Azure Container Apps. Validate-only until the user
# approves spend: see docs/runbooks/azure-dev.md before any plan/apply.
terraform {
  required_version = ">= 1.11.0"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "5.16.0" }
    random  = { source = "hashicorp/random", version = "3.9.1" }
  }
  # shortcut: local state (no secrets in it: DB password is write-only); move to an azurerm
  # backend in a separate state RG before a second person applies.
}

provider "azurerm" {
  features {}
  subscription_id     = var.subscription_id
  storage_use_azuread = true # shared keys are disabled on the artifact account
}

data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 6
  special = false
  upper   = false
}

locals {
  prefix  = "aegis-${var.environment}"
  compact = "aegis${var.environment}${random_string.suffix.result}" # for names that forbid hyphens
  tags    = merge(var.tags, { environment = var.environment, managed-by = "terraform" })
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.prefix}"
  location = var.location
  tags     = local.tags
}

module "network" {
  source              = "../../modules/network"
  name_prefix         = local.prefix
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

module "registry" {
  source              = "../../modules/registry"
  name                = local.compact
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

module "keyvault" {
  source                = "../../modules/keyvault"
  name                  = "kv-${local.prefix}-${random_string.suffix.result}"
  location              = var.location
  resource_group_name   = azurerm_resource_group.this.name
  tenant_id             = data.azurerm_client_config.current.tenant_id
  deployer_principal_id = data.azurerm_client_config.current.object_id
  tags                  = local.tags
}

module "storage" {
  source              = "../../modules/storage"
  name                = "st${local.compact}"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

module "identity" {
  source                = "../../modules/identity"
  name                  = "id-${local.prefix}-apps"
  location              = var.location
  resource_group_name   = azurerm_resource_group.this.name
  acr_id                = module.registry.id
  key_vault_id          = module.keyvault.id
  artifact_container_id = module.storage.container_id
  tags                  = local.tags
}

module "postgres" {
  source              = "../../modules/postgres"
  name                = "psql-${local.prefix}-${random_string.suffix.result}"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  delegated_subnet_id = module.network.postgres_subnet_id
  private_dns_zone_id = module.network.postgres_private_dns_zone_id
  key_vault_id        = module.keyvault.id
  password_version    = var.db_password_version
  tags                = local.tags
}

module "container_apps" {
  count = var.deploy_apps ? 1 : 0

  source                 = "../../modules/container_apps"
  name_prefix            = local.prefix
  location               = var.location
  resource_group_name    = azurerm_resource_group.this.name
  subnet_id              = module.network.aca_subnet_id
  identity_id            = module.identity.id
  identity_client_id     = module.identity.client_id
  acr_login_server       = module.registry.login_server
  database_url_secret_id = module.postgres.database_url_secret_id
  apps                   = var.apps
  common_env = {
    AEGIS_ARTIFACT_BLOB_ENDPOINT = module.storage.blob_endpoint
    AEGIS_ARTIFACT_CONTAINER     = module.storage.container_name
  }
  tags = local.tags
}

# --- Cost guardrails ----------------------------------------------------------

resource "azurerm_monitor_action_group" "budget" {
  name                = "ag-${local.prefix}-budget"
  resource_group_name = azurerm_resource_group.this.name
  short_name          = "aegisbudget" # max 12 chars
  tags                = local.tags

  email_receiver {
    name                    = "owner"
    email_address           = var.budget_alert_email
    use_common_alert_schema = true
  }
}

resource "azurerm_consumption_budget_resource_group" "this" {
  name              = "budget-${local.prefix}"
  resource_group_id = azurerm_resource_group.this.id
  amount            = var.budget_amount
  time_grain        = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }

  notification {
    enabled        = true
    operator       = "GreaterThanOrEqualTo"
    threshold      = var.budget_alert_threshold_percent
    threshold_type = "Actual"
    contact_groups = [azurerm_monitor_action_group.budget.id]
  }

  notification {
    enabled        = true
    operator       = "GreaterThanOrEqualTo"
    threshold      = 100
    threshold_type = "Forecasted"
    contact_groups = [azurerm_monitor_action_group.budget.id]
  }

  lifecycle {
    # start_date is fixed at creation; plantimestamp() would otherwise drift every month.
    ignore_changes = [time_period]
  }
}
