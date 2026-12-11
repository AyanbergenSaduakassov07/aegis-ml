# Container Apps environment (workload profiles, Consumption profile only, VNet-injected)
# plus one app per entry in var.apps: the API, the worker and N BentoML model services.
terraform {
  required_version = ">= 1.11.0"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "5.16.0" }
  }
}

locals {
  consumption_profile = "Consumption"
  db_secret_name      = "aegis-database-url"
}

resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${var.name_prefix}"
  location            = var.location
  resource_group_name = var.resource_group_name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = var.log_daily_quota_gb # hard cap on the main variable cost
  tags                = var.tags
}

resource "azurerm_container_app_environment" "this" {
  name                               = "cae-${var.name_prefix}"
  location                           = var.location
  resource_group_name                = var.resource_group_name
  log_analytics_workspace_id         = azurerm_log_analytics_workspace.this.id
  logs_destination                   = "log-analytics"
  infrastructure_subnet_id           = var.subnet_id
  infrastructure_resource_group_name = "ME_cae-${var.name_prefix}" # Azure-managed RG; named so cleanup can find it
  internal_load_balancer_enabled     = false
  zone_redundancy_enabled            = false
  tags                               = var.tags

  workload_profile {
    name                  = local.consumption_profile
    workload_profile_type = local.consumption_profile
  }
}

resource "azurerm_container_app" "this" {
  for_each = var.apps

  name                         = "ca-${var.name_prefix}-${each.key}"
  container_app_environment_id = azurerm_container_app_environment.this.id
  resource_group_name          = var.resource_group_name
  revision_mode                = "Single"
  workload_profile_name        = local.consumption_profile
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [var.identity_id]
  }

  # Image pull uses the managed identity (AcrPull); no registry passwords anywhere.
  registry {
    server   = var.acr_login_server
    identity = var.identity_id
  }

  dynamic "secret" {
    for_each = each.value.needs_database ? [1] : []
    content {
      name                = local.db_secret_name
      key_vault_secret_id = var.database_url_secret_id
      identity            = var.identity_id
    }
  }

  dynamic "ingress" {
    for_each = each.value.port == null ? [] : [1]
    content {
      target_port      = each.value.port
      external_enabled = each.value.external
      transport        = "auto"
      traffic_weight {
        latest_revision = true
        percentage      = 100
      }
    }
  }

  template {
    min_replicas = each.value.min_replicas
    max_replicas = each.value.max_replicas

    container {
      name   = each.key
      image  = "${var.acr_login_server}/${each.value.image}"
      cpu    = each.value.cpu
      memory = each.value.memory

      env {
        name  = "AZURE_CLIENT_ID" # lets DefaultAzureCredential pick the user-assigned identity
        value = var.identity_client_id
      }

      dynamic "env" {
        for_each = merge(var.common_env, each.value.env)
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = each.value.needs_database ? [1] : []
        content {
          name        = "AEGIS_DATABASE_URL"
          secret_name = local.db_secret_name
        }
      }

      dynamic "liveness_probe" {
        for_each = each.value.port == null ? [] : [1]
        content {
          transport               = "HTTP"
          port                    = each.value.port
          path                    = each.value.liveness_path
          initial_delay           = 10
          interval_seconds        = 15
          failure_count_threshold = 3
        }
      }

      dynamic "readiness_probe" {
        for_each = each.value.port == null ? [] : [1]
        content {
          transport               = "HTTP"
          port                    = each.value.port
          path                    = each.value.readiness_path
          interval_seconds        = 10
          failure_count_threshold = 3
        }
      }
    }
  }
}
