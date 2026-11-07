variable "aws_region" {
  description = "AWS region trien khai"
  type        = string
  default     = "ap-southeast-1"
}

variable "suffix" {
  description = "Hau to gan vao ten bucket/endpoint de tranh trung lap toan cuc"
  type        = string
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
