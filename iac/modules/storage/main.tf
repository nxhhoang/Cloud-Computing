# Module: Storage - FR-04, FR-06, FR-09
# DynamoDB: readings / anomalies / devices (on-demand, PK device_id)
# S3: raw (data lake + quarantine), model (versioning), dashboard (static hosting)

# ---------------------------------------------------------------- DynamoDB

resource "aws_dynamodb_table" "readings" {
  name         = "readings"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "device_id"
  range_key    = "ts"

  attribute {
    name = "device_id"
    type = "S"
  }
  attribute {
    name = "ts"
    type = "S"
  }

  # FR-04: only keep "recent data" - TTL of 7 days
  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  # demo: wipe everything on terraform destroy (NFR-04)
  deletion_protection_enabled = false
}

resource "aws_dynamodb_table" "anomalies" {
  name         = "anomalies"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "device_id"
  range_key    = "ts"

  attribute {
    name = "device_id"
    type = "S"
  }
  attribute {
    name = "ts"
    type = "S"
  }
}

resource "aws_dynamodb_table" "devices" {
  name         = "devices"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "device_id"

  attribute {
    name = "device_id"
    type = "S"
  }
}

# ---------------------------------------------------------------- S3

resource "aws_s3_bucket" "raw" {
  bucket        = "skab-raw-${var.suffix}"
  force_destroy = true
}

resource "aws_s3_bucket_lifecycle_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id

  # report/text/system-architecture.tex: raw data is kept long-term,
  # storage class transitions handled by lifecycle policy
  rule {
    id     = "transition-old-raw"
    status = "Enabled"

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
  }
}

resource "aws_s3_bucket" "model" {
  bucket        = "skab-model-${var.suffix}"
  force_destroy = true
}

# report: model bucket has versioning enabled for rollback (FR-12)
resource "aws_s3_bucket_versioning" "model" {
  bucket = aws_s3_bucket.model.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket" "dashboard" {
  bucket        = "skab-dashboard-${var.suffix}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "dashboard" {
  bucket = aws_s3_bucket.dashboard.id

  # S3 website hosting requires public-read for static pages (read-only API, no secrets)
  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false
}

resource "aws_s3_bucket_website_configuration" "dashboard" {
  bucket = aws_s3_bucket.dashboard.id

  index_document {
    suffix = "index.html"
  }
}

resource "aws_s3_bucket_policy" "dashboard" {
  bucket = aws_s3_bucket.dashboard.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "PublicReadWebsite"
        Effect    = "Allow"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.dashboard.arn}/*"
      }
    ]
  })
}

# ---------------------------------------------------------------- Variables / Outputs

variable "suffix" {
  description = "Bucket name suffix to avoid global collisions"
  type        = string
}

output "table_readings" {
  value = aws_dynamodb_table.readings.name
}

output "table_anomalies" {
  value = aws_dynamodb_table.anomalies.name
}

output "table_devices" {
  value = aws_dynamodb_table.devices.name
}

output "table_readings_arn" {
  value = aws_dynamodb_table.readings.arn
}

output "table_anomalies_arn" {
  value = aws_dynamodb_table.anomalies.arn
}

output "table_devices_arn" {
  value = aws_dynamodb_table.devices.arn
}

output "raw_bucket" {
  value = aws_s3_bucket.raw.bucket
}

output "model_bucket" {
  value = aws_s3_bucket.model.bucket
}

output "dashboard_bucket" {
  value = aws_s3_bucket.dashboard.bucket
}

output "dashboard_url" {
  description = "Website endpoint of the dashboard"
  value       = "http://${aws_s3_bucket_website_configuration.dashboard.website_endpoint}"
}
