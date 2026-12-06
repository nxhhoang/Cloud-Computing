output "iot_endpoint" {
  description = "MQTT endpoint for the simulator to connect (TLS :8883)"
  value       = module.iot.endpoint
}

output "api_base_url" {
  description = "REST API base URL for the dashboard (stage included)"
  value       = module.api.base_url
}

output "dashboard_url" {
  description = "Dashboard static website URL (S3 website)"
  value       = module.storage.dashboard_url
}

output "alert_topic_arn" {
  description = "ARN of the SNS anomaly-alerts topic. The alert_email must be confirmed (check inbox for 'AWS Notification - Subscription Confirmation') before alerts can be received."
  value       = module.notify.topic_arn
}

output "model_bucket" {
  description = "Bucket holding model + metadata (target of make upload-model)"
  value       = module.storage.model_bucket
}

output "raw_bucket" {
  description = "Bucket holding raw readings and quarantine data"
  value       = module.storage.raw_bucket
}

output "dashboard_bucket" {
  description = "Bucket serving the static dashboard website"
  value       = module.storage.dashboard_bucket
}

output "ingest_dlq_url" {
  description = "SQS DLQ of the ingest function: inspect when readings keep failing"
  value       = module.lambda.ingest_dlq_url
}
