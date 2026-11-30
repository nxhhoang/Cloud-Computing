# Module: SNS - FR-07
# Topic anomaly-alerts: the ingest function publishes {device, ts, score} on anomalies.
# Publish permission is granted via the IAM identity policy of the Lambda role
# (see the lambda module), so no separate topic policy is needed.

resource "aws_sns_topic" "anomaly_alerts" {
  name = "anomaly-alerts"

  # demo: wipe on destroy
  force_destroy = true
}

# Operator email - requires manual confirmation ("Subscription Confirmation")
resource "aws_sns_topic_subscription" "operator" {
  topic_arn = aws_sns_topic.anomaly_alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ---------------------------------------------------------------- Variables / Outputs

variable "alert_email" {
  description = "Alert recipient email (FR-07)"
  type        = string
}

output "topic_arn" {
  value = aws_sns_topic.anomaly_alerts.arn
}
