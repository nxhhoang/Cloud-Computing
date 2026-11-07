output "iot_endpoint" {
  description = "Endpoint MQTT cho simulator ket noi (TLS :8883)"
  value       = module.iot.endpoint
}

output "api_base_url" {
  description = "Base URL cua REST API cho dashboard"
  value       = module.api.base_url
}

output "dashboard_url" {
  description = "URL web tinh cua dashboard (S3 website / CloudFront)"
  value       = module.storage.dashboard_url
}

output "sns_subscription_url" {
  description = "URL xac nhan dang ky email canh bao SNS"
  value       = module.notify.subscription_url
}
