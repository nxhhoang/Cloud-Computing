variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "ap-southeast-2"
}

variable "suffix" {
  description = "Suffix appended to bucket/endpoint names to avoid global collisions. Leave empty to auto-generate."
  type        = string
  default     = ""
}

variable "alert_email" {
  description = "Operator email receiving SNS alerts"
  type        = string
}

variable "budget_limit_usd" {
  description = "Maximum monthly budget for budget alerts"
  type        = number
  default     = 5
}

variable "sim_interval_seconds" {
  description = "Reading publish interval of the simulator in seconds"
  type        = number
  default     = 5
}

variable "device_ids" {
  description = "Virtual device list: each device gets its own IoT thing + certificate"
  type        = list(string)
  default = [
    "dev-01", "dev-02", "dev-03", "dev-04", "dev-05",
    "dev-06", "dev-07", "dev-08", "dev-09", "dev-10",
  ]
}

variable "api_stage" {
  description = "API Gateway stage name (e.g. dev)"
  type        = string
  default     = "dev"
}
