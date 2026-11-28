variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "ap-southeast-1"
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
  description = "Maximum monthly budget for budget alerts - NFR-04"
  type        = number
  default     = 5
}

variable "sim_interval_seconds" {
  description = "Reading publish interval of the simulator in seconds - NFR-02"
  type        = number
  default     = 5
}

variable "device_ids" {
  description = "Virtual device list: each device gets its own IoT thing + certificate (FR-01)"
  type        = list(string)
  default     = ["dev-01", "dev-02", "dev-03"]
}

variable "api_stage" {
  description = "API Gateway stage name (docs/API.md example: /dev)"
  type        = string
  default     = "dev"
}

variable "retrain_schedule" {
  description = "EventBridge schedule for the retrain loop (FR-12), e.g. rate(7 days)"
  type        = string
  default     = "rate(7 days)"
}
