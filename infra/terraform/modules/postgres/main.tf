# PostgreSQL Flexible Server, Burstable B1ms, VNet-injected (private access only).
# The admin password is ephemeral + write-only: it never lands in Terraform state.
# It is written once to Postgres and once (as AEGIS_DATABASE_URL) to Key Vault.
terraform {
  required_version = ">= 1.11.0"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "5.16.0" }
    random  = { source = "hashicorp/random", version = "3.9.1" }
  }
}

variable "name" {
  type        = string
  description = "Globally unique server name (becomes <name>.postgres.database.azure.com)."
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "delegated_subnet_id" {
  type = string
}

variable "private_dns_zone_id" {
  type = string
}

variable "key_vault_id" {
  type = string
}

variable "postgres_version" {
  type    = string
  default = "17" # matches compose.yml (postgres:17.x)
}

variable "sku_name" {
  type    = string
  default = "B_Standard_B1ms"
}

variable "storage_mb" {
  type    = number
  default = 32768 # smallest size; P4 tier
}

variable "database_name" {
  type    = string
  default = "aegis"
}

variable "admin_login" {
  type    = string
  default = "aegisadmin"
}

variable "password_version" {
  type        = number
  description = "Bump to rotate the admin password (updates Postgres and the Key Vault secret together)."
  default     = 1
}

variable "tags" {
  type = map(string)
}

# URL-safe alphabet so the password can sit in a connection string without escaping.
ephemeral "random_password" "admin" {
  length  = 32
  special = false
}

resource "azurerm_postgresql_flexible_server" "this" {
  name                              = var.name
  location                          = var.location
  resource_group_name               = var.resource_group_name
  version                           = var.postgres_version
  sku_name                          = var.sku_name
  storage_mb                        = var.storage_mb
  auto_grow_enabled                 = false
  backup_retention_days             = 7
  geo_redundant_backup_enabled      = false
  delegated_subnet_id               = var.delegated_subnet_id
  private_dns_zone_id               = var.private_dns_zone_id
  public_network_access_enabled     = false
  administrator_login               = var.admin_login
  administrator_password_wo         = ephemeral.random_password.admin.result
  administrator_password_wo_version = var.password_version
  tags                              = var.tags

  lifecycle {
    # Azure picks a zone when none is set; do not fight it on every plan.
    ignore_changes = [zone]
  }
}

resource "azurerm_postgresql_flexible_server_database" "aegis" {
  name      = var.database_name
  server_id = azurerm_postgresql_flexible_server.this.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "azurerm_key_vault_secret" "database_url" {
  name         = "aegis-database-url"
  key_vault_id = var.key_vault_id
  content_type = "postgresql-url"
  value_wo = format(
    "postgresql+psycopg://%s:%s@%s:5432/%s?sslmode=require",
    var.admin_login,
    ephemeral.random_password.admin.result,
    azurerm_postgresql_flexible_server.this.fqdn,
    azurerm_postgresql_flexible_server_database.aegis.name,
  )
  value_wo_version = var.password_version
}

output "fqdn" {
  value = azurerm_postgresql_flexible_server.this.fqdn
}

output "database_url_secret_id" {
  description = "Versionless secret id, so Container Apps pick up rotations."
  value       = azurerm_key_vault_secret.database_url.versionless_id
}
