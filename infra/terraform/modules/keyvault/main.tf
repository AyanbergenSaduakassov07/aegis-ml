# Key Vault in RBAC mode (no access policies). The deployer gets Secrets Officer so
# Terraform can write secrets; apps get Secrets User via the identity module.
terraform {
  required_version = ">= 1.11.0"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "5.16.0" }
  }
}

variable "name" {
  type        = string
  description = "Globally unique, 3-24 characters."

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9-]{1,22}[a-zA-Z0-9]$", var.name))
    error_message = "Key Vault name must be 3-24 chars, start with a letter, alphanumerics and hyphens."
  }
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "tenant_id" {
  type = string
}

variable "deployer_principal_id" {
  type        = string
  description = "Object id of the principal running terraform apply."
}

variable "purge_protection_enabled" {
  type        = bool
  description = "Off in dev so destroy + re-create with the same name works. Turn on for anything long-lived."
  default     = false
}

variable "tags" {
  type = map(string)
}

resource "azurerm_key_vault" "this" {
  name                       = var.name
  location                   = var.location
  resource_group_name        = var.resource_group_name
  tenant_id                  = var.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = var.purge_protection_enabled
  soft_delete_retention_days = 7
  # shortcut: public endpoint (RBAC-gated) so a laptop can write secrets and ACA can resolve
  # references without a private endpoint (~$7/mo); add a PE + network_acls Deny before prod.
  public_network_access_enabled = true
  tags                          = var.tags
}

resource "azurerm_role_assignment" "deployer" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = var.deployer_principal_id
}

output "id" {
  value = azurerm_key_vault.this.id
  # Secret writes need the deployer grant first (RBAC can still lag a few minutes; re-run apply on 403).
  depends_on = [azurerm_role_assignment.deployer]
}

output "vault_uri" {
  value = azurerm_key_vault.this.vault_uri
}
