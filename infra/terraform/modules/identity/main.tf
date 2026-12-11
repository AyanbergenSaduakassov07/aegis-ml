# One user-assigned identity shared by the Container Apps. Each role is scoped to the
# single resource it needs (registry, vault, blob container), never the resource group.
terraform {
  required_version = ">= 1.11.0"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "5.16.0" }
  }
}

variable "name" {
  type = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "acr_id" {
  type = string
}

variable "key_vault_id" {
  type = string
}

variable "artifact_container_id" {
  type        = string
  description = "ARM id of the blob container the apps read/write artifacts in."
}

variable "tags" {
  type = map(string)
}

resource "azurerm_user_assigned_identity" "this" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

locals {
  # Static keys so for_each is known at plan time even though scopes are not.
  role_assignments = {
    acr_pull   = { scope = var.acr_id, role = "AcrPull" }
    kv_secrets = { scope = var.key_vault_id, role = "Key Vault Secrets User" }
    blob_rw    = { scope = var.artifact_container_id, role = "Storage Blob Data Contributor" }
  }
}

resource "azurerm_role_assignment" "this" {
  for_each             = local.role_assignments
  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.this.principal_id
  principal_type       = "ServicePrincipal"
}

output "id" {
  value = azurerm_user_assigned_identity.this.id
  # Apps must not start pulling images or secrets before the grants exist.
  depends_on = [azurerm_role_assignment.this]
}

output "client_id" {
  value = azurerm_user_assigned_identity.this.client_id
}

output "principal_id" {
  value = azurerm_user_assigned_identity.this.principal_id
}
