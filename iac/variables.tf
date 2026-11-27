variable "aws_region" {
  description = "AWS region trien khai"
  type        = string
  default     = "ap-southeast-1"
}

variable "suffix" {
  description = "Hau to gan vao ten bucket/endpoint de tranh trung lap toan cuc. De trong se tu sinh ngau nhien."
  type        = string
  default     = ""
}

variable "alert_email" {
  description = "Email nguoi van hanh nhan canh bao SNS"
  type        = string
}

variable "budget_limit_usd" {
  description = "Ngan sach toi da (USD) cho budget alert - NFR-04"
  type        = number
  default     = 5
}

variable "sim_interval_seconds" {
  description = "Chu ky phat reading cua simulator (giay) - NFR-02"
  type        = number
  default     = 5
}

variable "device_ids" {
  description = "Danh sach thiet bi ao: moi thiet bi = 1 IoT thing + chung chi rieng (FR-01)"
  type        = list(string)
  default     = ["dev-01", "dev-02", "dev-03"]
}

variable "api_stage" {
  description = "Ten stage cua API Gateway (docs/API.md vi du /dev)"
  type        = string
  default     = "dev"
}

variable "retrain_schedule" {
  description = "Lich EventBridge kick hoat vong retrain (FR-12), vi du rate(7 days)"
  type        = string
  default     = "rate(7 days)"
}
