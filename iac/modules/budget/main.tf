# Module: AWS Budgets - NFR-04
# Monthly budget, alerts via SNS when spend crosses 50/80/100% of the limit.
# Uses a separate topic (budget-alerts) so cost alerts stay decoupled from
# data anomaly alerts.

resource "aws_sns_topic" "budget_alerts" {
  name          = "budget-alerts"
  force_destroy = true
}

# Budgets need a topic policy allowing the budgets.amazonaws.com service to publish
data "aws_caller_identity" "current" {}

resource "aws_sns_topic_policy" "budget" {
  arn = aws_sns_topic.budget_alerts.arn

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowBudgetsToPublish"
        Effect    = "Allow"
        Principal = {
          Service = "budgets.amazonaws.com"
        }
        Action   = "SNS:Publish"
        Resource = aws_sns_topic.budget_alerts.arn
        Condition = {
          StringEquals = {
            "aws:SourceAccount" = data.aws_caller_identity.current.account_id
          }
        }
      }
    ]
  })
}

resource "aws_sns_topic_subscription" "operator" {
  topic_arn = aws_sns_topic.budget_alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_budgets_budget" "monthly" {
  name        = "skab-monthly-budget"
  budget_type = "COST"
  limit_amount = var.limit_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Alert when actual spend crosses 50/80/100% of the budget
  notification {
    comparison_operator      = "GREATER_THAN"
    threshold                = 50
    threshold_type           = "PERCENTAGE"
    notification_type        = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.budget_alerts.arn]
  }

  notification {
    comparison_operator      = "GREATER_THAN"
    threshold                = 80
    threshold_type           = "PERCENTAGE"
    notification_type        = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.budget_alerts.arn]
  }

  notification {
    comparison_operator      = "GREATER_THAN"
    threshold                = 100
    threshold_type           = "PERCENTAGE"
    notification_type        = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.budget_alerts.arn]
  }
}

# ---------------------------------------------------------------- Variables

variable "limit_usd" {
  description = "Maximum monthly budget (USD)"
  type        = number
}

variable "alert_email" {
  type = string
}
