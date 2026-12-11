output "resource_group_name" {
  value = azurerm_resource_group.this.name
}

output "acr_login_server" {
  value = module.registry.login_server
}

output "key_vault_uri" {
  value = module.keyvault.vault_uri
}

output "postgres_fqdn" {
  value = module.postgres.fqdn
}

output "artifact_blob_endpoint" {
  value = module.storage.blob_endpoint
}

output "apps_identity_client_id" {
  value = module.identity.client_id
}

output "app_fqdns" {
  value = var.deploy_apps ? module.container_apps[0].app_fqdns : {}
}
