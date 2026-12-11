# Offline plan with mocked providers: no Azure credentials, nothing created.
# Run: terraform test -var-file=terraform.tfvars.example
mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id = "00000000-0000-0000-0000-000000000000"
      object_id = "00000000-0000-0000-0000-000000000000"
    }
  }
}

mock_provider "random" {}

run "infra_only_phase" {
  command = plan

  assert {
    condition     = length(module.container_apps) == 0
    error_message = "Phase 1 must not create Container Apps."
  }
}

run "full_stack_with_apps" {
  command = plan

  variables {
    deploy_apps = true
  }

  assert {
    condition     = length(module.container_apps) == 1
    error_message = "deploy_apps = true must create the Container Apps module."
  }
}

run "rejects_missing_mandatory_tag" {
  command = plan

  variables {
    tags = { project = "aegis-ml", owner = "x", cost-center = "y" }
  }

  expect_failures = [var.tags]
}
