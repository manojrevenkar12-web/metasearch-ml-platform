variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "environment" {
  type    = string
  default = "staging"
}

variable "kubernetes_version" {
  type    = string
  default = "1.31"
}

variable "private_subnet_ids" {
  type    = list(string)
  default = ["subnet-00000000000000001", "subnet-00000000000000002"]
}

variable "msk_security_group_ids" {
  type    = list(string)
  default = ["sg-00000000000000001"]
}

variable "training_max_nodes" {
  type    = number
  default = 20
}

# Mirrors budget_eur_month in contracts/*.yml (AWS budgets are in USD; the platform converts monthly).
variable "contract_budgets_eur" {
  type = map(number)
  default = {
    fare_advice    = 2400
    price_alerts   = 900
    trip_assistant = 6000
  }
}

variable "budget_alert_email" {
  type    = string
  default = "ml-platform@example.com"
}
