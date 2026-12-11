variable "name_prefix" {
  type = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "subnet_id" {
  type        = string
  description = "Subnet delegated to Microsoft.App/environments."
}

variable "identity_id" {
  type = string
}

variable "identity_client_id" {
  type = string
}

variable "acr_login_server" {
  type = string
}

variable "database_url_secret_id" {
  type        = string
  description = "Versionless Key Vault secret id holding AEGIS_DATABASE_URL."
}

variable "log_daily_quota_gb" {
  type    = number
  default = 0.5
}

variable "common_env" {
  type        = map(string)
  description = "Non-secret env vars set on every app."
  default     = {}
}

variable "apps" {
  description = <<-EOT
    One Container App per key. port = null means no ingress and no probes (the worker).
    image is "<repo>:<tag>" inside the ACR; tags must be explicit and not "latest".
  EOT
  type = map(object({
    image          = string
    cpu            = number
    memory         = string
    min_replicas   = number
    max_replicas   = number
    port           = optional(number)
    external       = optional(bool, false)
    liveness_path  = optional(string, "/healthz")
    readiness_path = optional(string, "/healthz")
    needs_database = optional(bool, false)
    env            = optional(map(string), {})
  }))

  validation {
    condition = alltrue([
      for a in values(var.apps) : can(regex("^[a-z0-9._/-]+:[A-Za-z0-9._-]+$", a.image)) && !endswith(a.image, ":latest")
    ])
    error_message = "Each image must be <repo>:<tag> with an explicit, non-latest tag."
  }

  validation {
    condition     = alltrue([for k in keys(var.apps) : can(regex("^[a-z][a-z0-9-]{0,20}$", k))])
    error_message = "App keys must be lowercase, start with a letter, max 21 chars (Container App names cap at 32)."
  }
}

variable "tags" {
  type = map(string)
}
