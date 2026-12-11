# Offline plan with a mocked provider: checks app wiring and input validation.
mock_provider "azurerm" {}

variables {
  name_prefix            = "aegis-test"
  location               = "westeurope"
  resource_group_name    = "rg-test"
  subnet_id              = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/v/subnets/s"
  identity_id            = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id"
  identity_client_id     = "00000000-0000-0000-0000-000000000000"
  acr_login_server       = "aegistest.azurecr.io"
  database_url_secret_id = "https://kv-test.vault.azure.net/secrets/aegis-database-url"
  tags                   = { project = "aegis-ml" }
  apps = {
    api    = { image = "aegis-api:0.1.0", cpu = 0.5, memory = "1Gi", min_replicas = 0, max_replicas = 2, port = 8000, external = true, needs_database = true }
    worker = { image = "aegis-worker:0.1.0", cpu = 0.25, memory = "0.5Gi", min_replicas = 1, max_replicas = 1, needs_database = true }
  }
}

run "wires_ingress_probes_and_secrets" {
  command = plan

  assert {
    condition     = azurerm_container_app.this["api"].ingress[0].external_enabled && length(azurerm_container_app.this["worker"].ingress) == 0
    error_message = "API must have external ingress; worker must have none."
  }

  assert {
    condition     = length(azurerm_container_app.this["worker"].template[0].container[0].liveness_probe) == 0
    error_message = "Worker has no port, so it must have no HTTP probes."
  }

  assert {
    condition     = one(azurerm_container_app.this["api"].secret).key_vault_secret_id == var.database_url_secret_id
    error_message = "API database secret must be a Key Vault reference."
  }

  assert {
    condition     = azurerm_container_app.this["api"].template[0].container[0].image == "aegistest.azurecr.io/aegis-api:0.1.0"
    error_message = "Image must be prefixed with the ACR login server."
  }
}

run "rejects_latest_image_tag" {
  command = plan

  variables {
    apps = {
      api = { image = "aegis-api:latest", cpu = 0.5, memory = "1Gi", min_replicas = 0, max_replicas = 1, port = 8000 }
    }
  }

  expect_failures = [var.apps]
}
