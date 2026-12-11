output "environment_id" {
  value = azurerm_container_app_environment.this.id
}

output "default_domain" {
  value = azurerm_container_app_environment.this.default_domain
}

output "app_fqdns" {
  description = "Ingress FQDN per app (internal apps resolve only inside the environment)."
  value = {
    for k, app in azurerm_container_app.this : k => try(app.ingress[0].fqdn, null)
  }
}
