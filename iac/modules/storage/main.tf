# Module: Storage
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

  # Only recent data is kept: items expire after 7 days
  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  # Allow terraform destroy to delete the table even with items inside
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

  # Transition old raw objects to a cheaper storage class
  rule {
    id     = "transition-old-raw"
    status = "Enabled"

    # Empty filter: the rule applies to every object in the bucket
    filter {}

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

# Versioning enables model rollback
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

# Keep the bucket private; CloudFront OAC below is the only reader.
resource "aws_s3_bucket_public_access_block" "dashboard" {
  bucket = aws_s3_bucket.dashboard.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_cloudfront_origin_access_control" "dashboard" {
  name                              = "skab-dashboard-oac"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_cloudfront_cache_policy" "optimized" {
  name = "Managed-CachingOptimized"
}

resource "aws_cloudfront_distribution" "dashboard" {
  enabled             = true
  default_root_object = "index.html"
  price_class         = "PriceClass_All"
  comment             = "skab-dashboard"
  wait_for_deployment = false

  origin {
    domain_name              = aws_s3_bucket.dashboard.bucket_regional_domain_name
    origin_id                = "dashboard-s3"
    origin_access_control_id = aws_cloudfront_origin_access_control.dashboard.id
  }

  default_cache_behavior {
    target_origin_id       = "dashboard-s3"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    cache_policy_id        = data.aws_cloudfront_cache_policy.optimized.id
    compress               = true
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

# Only this CloudFront distribution may read objects; the bucket stays private.
resource "aws_s3_bucket_policy" "dashboard" {
  bucket = aws_s3_bucket.dashboard.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowCloudFrontOAC"
        Effect = "Allow"
        Principal = {
          Service = "cloudfront.amazonaws.com"
        }
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.dashboard.arn}/*"
        Condition = {
          StringEquals = {
            "AWS:SourceArn" = aws_cloudfront_distribution.dashboard.arn
          }
        }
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
  description = "CloudFront HTTPS URL of the dashboard"
  value       = "https://${aws_cloudfront_distribution.dashboard.domain_name}"
}
