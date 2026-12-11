variable "subscription_id" {
  type        = string
  description = "Target subscription (azurerm requires it explicitly)."
}

variable "location" {
  type    = string
  default = "westeurope"
}

variable "environment" {
  type    = string
  default = "dev"

  validation {
    condition     = can(regex("^[a-z0-9]{2,6}$", var.environment))
    error_message = "environment must be 2-6 lowercase alphanumerics (it is embedded in length-limited names)."
  }
}

variable "tags" {
  type        = map(string)
  description = "Must include project, owner, cost-center and expires-on (YYYY-MM-DD)."

  validation {
    condition     = alltrue([for k in ["project", "owner", "cost-center", "expires-on"] : contains(keys(var.tags), k)])
    error_message = "tags must include project, owner, cost-center and expires-on."
  }

  validation {
    condition     = can(formatdate("YYYY-MM-DD", "${lookup(var.tags, "expires-on", "")}T00:00:00Z"))
    error_message = "tags.expires-on must be a date in YYYY-MM-DD form."
  }
}

variable "budget_amount" {
  type        = number
  description = "Monthly budget for the resource group, in the billing currency."
  default     = 50
}

variable "budget_alert_threshold_percent" {
  type        = number
  description = "Actual-spend alert threshold as a percent of budget_amount."
  default     = 80

  validation {
    condition     = var.budget_alert_threshold_percent > 0 && var.budget_alert_threshold_percent <= 1000
    error_message = "Threshold must be between 1 and 1000 percent."
  }
}

variable "budget_alert_email" {
  type = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.budget_alert_email))
    error_message = "budget_alert_email must be an email address."
  }
}

variable "db_password_version" {
  type        = number
  description = "Bump to rotate the Postgres admin password and its Key Vault secret."
  default     = 1
}

variable "deploy_apps" {
  type        = bool
  description = "false = phase 1 (infra only, so images can be pushed to ACR first); true = create Container Apps."
  default     = false
}

variable "apps" {
  description = "Container Apps to run; see modules/container_apps for the object shape."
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
  default = {}
}
