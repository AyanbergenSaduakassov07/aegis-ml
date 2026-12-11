variable "name_prefix" {
  type        = string
  description = "Prefix for resource names, e.g. aegis-dev."
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "address_space" {
  type        = string
  description = "VNet CIDR; must be a /16 (subnets are carved with cidrsubnet)."
  default     = "10.40.0.0/16"

  validation {
    condition     = can(cidrhost(var.address_space, 0)) && endswith(var.address_space, "/16")
    error_message = "address_space must be a valid /16 CIDR."
  }
}

variable "tags" {
  type = map(string)
}
