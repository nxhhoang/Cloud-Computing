# Module: Lambda
# 2 functions: ingest / query, each with its own least-privilege IAM role.
# Source code is zipped from lambdas/<fn>/.build (created by ./scripts/package_lambdas.sh).

# ---------------------------------------------------------------- DLQ

resource "aws_sqs_queue" "ingest_dlq" {
  name                      = "ingest-dlq"
  message_retention_seconds = 1209600 # 14 days
}

# ---------------------------------------------------------------- Role: ingest

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ingest" {
  name               = "skab-ingest-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

# CloudWatch logs
resource "aws_iam_role_policy_attachment" "ingest_logs" {
  role       = aws_iam_role.ingest.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "ingest" {
  name = "skab-ingest-policy"
  role = aws_iam_role.ingest.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "DynamoDBWrite"
        Effect = "Allow"
        Action = ["dynamodb:PutItem", "dynamodb:UpdateItem"]
        Resource = [
          var.table_readings_arn,
          var.table_anomalies_arn,
          var.table_devices_arn,
        ]
      },
      {
        Sid    = "S3RawWrite"
        Effect = "Allow"
        Action = ["s3:PutObject"]
        # raw/ and quarantine/ prefixes
        Resource = [
          "arn:aws:s3:::${var.raw_bucket}/raw/*",
          "arn:aws:s3:::${var.raw_bucket}/quarantine/*",
        ]
      },
      {
        Sid      = "S3ModelRead"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["arn:aws:s3:::${var.model_bucket}/*"]
      },
      {
        Sid      = "SNSPublishAlert"
        Effect   = "Allow"
        Action   = ["sns:Publish"]
        Resource = [var.alert_topic_arn]
      },
      {
        Sid      = "SQSFailureDestination"
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = [aws_sqs_queue.ingest_dlq.arn]
      },
    ]
  })
}

# ---------------------------------------------------------------- Role: query

resource "aws_iam_role" "query" {
  name               = "skab-query-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "query_logs" {
  role       = aws_iam_role.query.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "query" {
  name = "skab-query-policy"
  role = aws_iam_role.query.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "DynamoDBRead"
        Effect = "Allow"
        Action = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:Scan"]
        Resource = [
          var.table_readings_arn,
          var.table_anomalies_arn,
          var.table_devices_arn,
        ]
      },
    ]
  })
}

# ---------------------------------------------------------------- Packaging

data "archive_file" "ingest" {
  type        = "zip"
  source_dir  = "${path.module}/../../../lambdas/ingest/.build"
  output_path = "${path.module}/../../../lambdas/ingest/.build.zip"
  excludes    = ["__pycache__"]
}

data "archive_file" "query" {
  type        = "zip"
  source_dir  = "${path.module}/../../../lambdas/query/.build"
  output_path = "${path.module}/../../../lambdas/query/.build.zip"
  excludes    = ["__pycache__"]
}

# Direct Lambda uploads are capped at ~70MB; the ingest package (sklearn)
# is larger, so upload it to S3 and deploy from there.
resource "aws_s3_object" "ingest_package" {
  bucket      = var.model_bucket
  key         = "lambda/ingest.zip"
  source      = data.archive_file.ingest.output_path
  source_hash = data.archive_file.ingest.output_base64sha256
}

locals {
  runtime = "python3.12"
}

# ---------------------------------------------------------------- Function: ingest

resource "aws_lambda_function" "ingest" {
  function_name = "ingest"
  role          = aws_iam_role.ingest.arn
  runtime       = local.runtime
  handler       = "handler.handler"

  s3_bucket        = var.model_bucket
  s3_key           = aws_s3_object.ingest_package.key
  source_code_hash = data.archive_file.ingest.output_base64sha256

  # sklearn plus the model load on cold start need memory and time
  memory_size = 1024
  timeout     = 30

  environment {
    variables = {
      TABLE_READINGS  = var.table_readings
      TABLE_ANOMALIES = var.table_anomalies
      TABLE_DEVICES   = var.table_devices
      RAW_BUCKET      = var.raw_bucket
      MODEL_BUCKET    = var.model_bucket
      ALERT_TOPIC_ARN = var.alert_topic_arn
    }
  }

  depends_on = [aws_iam_role_policy_attachment.ingest_logs]
}

# Readings that keep failing go to the DLQ after retries are exhausted
resource "aws_lambda_function_event_invoke_config" "ingest" {
  function_name                = aws_lambda_function.ingest.function_name
  maximum_retry_attempts       = 2
  maximum_event_age_in_seconds = 3600

  destination_config {
    on_failure {
      destination = aws_sqs_queue.ingest_dlq.arn
    }
  }
}

# ---------------------------------------------------------------- Function: query

resource "aws_lambda_function" "query" {
  function_name = "query"
  role          = aws_iam_role.query.arn
  runtime       = local.runtime
  handler       = "handler.handler"

  filename         = data.archive_file.query.output_path
  source_code_hash = data.archive_file.query.output_base64sha256

  memory_size = 256
  timeout     = 10

  environment {
    variables = {
      TABLE_READINGS      = var.table_readings
      TABLE_ANOMALIES     = var.table_anomalies
      TABLE_DEVICES       = var.table_devices
      STALE_AFTER_SECONDS = tostring(var.stale_after_seconds)
    }
  }

  depends_on = [aws_iam_role_policy_attachment.query_logs]
}

# ---------------------------------------------------------------- Monitoring

data "aws_region" "current" {}

# Lambda creates this log group implicitly on first invocation; managing it
# here lets the metric filter below reference it and sets retention.
resource "aws_cloudwatch_log_group" "ingest" {
  name              = "/aws/lambda/${aws_lambda_function.ingest.function_name}"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_metric_filter" "invalid_reading" {
  name           = "ingest-invalid-reading"
  log_group_name = aws_cloudwatch_log_group.ingest.name
  pattern        = "\"Invalid reading\""

  metric_transformation {
    name          = "InvalidReadings"
    namespace     = "SKAB/Ingest"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "invalid_reading" {
  alarm_name          = "ingest-invalid-readings"
  alarm_description   = "More than 5 invalid readings in 5 minutes"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "InvalidReadings"
  namespace           = "SKAB/Ingest"
  period              = 300
  statistic           = "Sum"
  threshold           = 5
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alert_topic_arn]
}

resource "aws_cloudwatch_dashboard" "overview" {
  dashboard_name = "skab-anomaly-overview"

  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6
        properties = {
          title  = "Lambda invocations and errors"
          region = data.aws_region.current.name
          stat   = "Sum"
          period = 300
          metrics = [
            ["AWS/Lambda", "Invocations", "FunctionName", "ingest"],
            [".", "Errors", ".", "."],
            ["AWS/Lambda", "Invocations", "FunctionName", "query"],
            [".", "Errors", ".", "."],
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 0
        width  = 12
        height = 6
        properties = {
          title  = "Invalid readings"
          region = data.aws_region.current.name
          stat   = "Sum"
          period = 300
          metrics = [
            ["SKAB/Ingest", "InvalidReadings"],
          ]
        }
      },
    ]
  })
}

# ---------------------------------------------------------------- Variables / Outputs

variable "table_readings" {
  type = string
}

variable "table_anomalies" {
  type = string
}

variable "table_devices" {
  type = string
}

variable "table_readings_arn" {
  type = string
}

variable "table_anomalies_arn" {
  type = string
}

variable "table_devices_arn" {
  type = string
}

variable "raw_bucket" {
  type = string
}

variable "model_bucket" {
  type = string
}

variable "alert_topic_arn" {
  type = string
}

variable "stale_after_seconds" {
  description = "How long since last_seen before a device is marked stale (2 publish intervals)"
  type        = number
  default     = 10
}

output "ingest_function_name" {
  value = aws_lambda_function.ingest.function_name
}

output "ingest_function_arn" {
  value = aws_lambda_function.ingest.arn
}

output "query_function_name" {
  value = aws_lambda_function.query.function_name
}

output "query_function_arn" {
  value = aws_lambda_function.query.arn
}

output "ingest_dlq_url" {
  value = aws_sqs_queue.ingest_dlq.url
}
