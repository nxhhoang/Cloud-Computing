# Module: Lambda - FR-03..FR-08, FR-12; NFR-03, NFR-07
# 3 functions: ingest / query / retrain, each with its own least-privilege IAM role.
# Source code is zipped from lambdas/<fn>/.build (created by ./scripts/package_lambdas.sh).

# ---------------------------------------------------------------- DLQ (NFR-07)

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

# CloudWatch logs (NFR-05)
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
        # raw/ and quarantine/ (FR-03, FR-04)
        Resource = [
          "arn:aws:s3:::${var.raw_bucket}/raw/*",
          "arn:aws:s3:::${var.raw_bucket}/quarantine/*",
        ]
      },
      {
        Sid       = "S3ModelRead"
        Effect    = "Allow"
        Action    = ["s3:GetObject"]
        Resources = ["arn:aws:s3:::${var.model_bucket}/*"]
      },
      {
        Sid       = "SNSPublishAlert"
        Effect    = "Allow"
        Action    = ["sns:Publish"]
        Resources = [var.alert_topic_arn]
      },
      {
        Sid       = "SQSFailureDestination"
        Effect    = "Allow"
        Action    = ["sqs:SendMessage"]
        Resources = [aws_sqs_queue.ingest_dlq.arn]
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

# ---------------------------------------------------------------- Role: retrain

resource "aws_iam_role" "retrain" {
  name               = "skab-retrain-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "retrain_logs" {
  role       = aws_iam_role.retrain.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "retrain" {
  name = "skab-retrain-policy"
  role = aws_iam_role.retrain.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "DynamoDBScanReadings"
        Effect = "Allow"
        Action = ["dynamodb:Scan"]
        # Scan needs permission on both the table and its indexes
        Resource = [
          "arn:aws:dynamodb:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:table/${var.table_readings}",
          "arn:aws:dynamodb:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:table/${var.table_readings}/*",
        ]
      },
      {
        Sid       = "S3ModelReadWrite"
        Effect    = "Allow"
        Action    = ["s3:GetObject", "s3:PutObject"]
        Resources = ["arn:aws:s3:::${var.model_bucket}/*"]
      },
      {
        Sid       = "CloudWatchPutMetric"
        Effect    = "Allow"
        Action    = ["cloudwatch:PutMetricData"]
        Resources = ["*"]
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

data "archive_file" "retrain" {
  type        = "zip"
  source_dir  = "${path.module}/../../../lambdas/retrain/.build"
  output_path = "${path.module}/../../../lambdas/retrain/.build.zip"
  excludes    = ["__pycache__"]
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

  filename         = data.archive_file.ingest.output_path
  source_code_hash = data.archive_file.ingest.output_base64sha256

  # sklearn + model load on cold start need memory + time (FR-05)
  memory_size = 1024
  timeout     = 30

  environment {
    variables = {
      TABLE_READINGS  = var.table_readings
      TABLE_ANOMALIES  = var.table_anomalies
      TABLE_DEVICES    = var.table_devices
      RAW_BUCKET       = var.raw_bucket
      MODEL_BUCKET     = var.model_bucket
      ALERT_TOPIC_ARN  = var.alert_topic_arn
    }
  }

  depends_on = [aws_iam_role_policy_attachment.ingest_logs]
}

# NFR-07: readings that keep failing go to the DLQ after retries are exhausted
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
      TABLE_READINGS     = var.table_readings
      TABLE_ANOMALIES    = var.table_anomalies
      TABLE_DEVICES      = var.table_devices
      STALE_AFTER_SECONDS = tostring(var.stale_after_seconds)
    }
  }

  depends_on = [aws_iam_role_policy_attachment.query_logs]
}

# ---------------------------------------------------------------- Function: retrain

resource "aws_lambda_function" "retrain" {
  function_name = "retrain"
  role          = aws_iam_role.retrain.arn
  runtime       = local.runtime
  handler       = "handler.handler"

  filename         = data.archive_file.retrain.output_path
  source_code_hash = data.archive_file.retrain.output_base64sha256

  # Scan + IF training: allow generous time (FR-12)
  memory_size = 2048
  timeout     = 900

  environment {
    variables = {
      TABLE_READINGS = var.table_readings
      MODEL_BUCKET   = var.model_bucket
      MAX_ROWS       = tostring(var.retrain_max_rows)
    }
  }

  depends_on = [aws_iam_role_policy_attachment.retrain_logs]
}

# ---------------------------------------------------------------- Data sources

data "aws_region" "current" {}

data "aws_caller_identity" "current" {}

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

variable "retrain_max_rows" {
  description = "Maximum number of readings to scan per retrain run"
  type        = number
  default     = 50000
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

output "retrain_function_arn" {
  value = aws_lambda_function.retrain.arn
}

output "ingest_dlq_url" {
  value = aws_sqs_queue.ingest_dlq.url
}
