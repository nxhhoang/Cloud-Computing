# Module: IoT Core
# One thing + X.509 certificate per virtual device; each policy only allows
# publishing to the device's own topic; the IoT Rule forwards messages
# to the ingest Lambda. Certificates are written out to simulator/certs/<device>/
# for the simulator to use (gitignored).

data "aws_iot_endpoint" "current" {
  endpoint_type = "iot:Data-ATS"
}

# AWS root CA so the simulator can verify the server
data "http" "amazon_root_ca1" {
  url = "https://www.amazontrust.com/repository/AmazonRootCA1.pem"
}

# ---------------------------------------------------------------- IoT Rule

resource "aws_iot_topic_rule" "readings_to_ingest" {
  name        = "readings_to_ingest"
  description = "Forward readings from topic device/+/reading to the ingest Lambda"
  enabled     = true
  sql         = "SELECT * FROM 'device/+/reading'"
  sql_version = "2016-03-23"

  lambda {
    function_arn = var.ingest_function_arn
  }
}

resource "aws_lambda_permission" "iot_invoke_ingest" {
  statement_id  = "iot-readings-invoke"
  action        = "lambda:InvokeFunction"
  function_name = var.ingest_function_name
  principal     = "iot.amazonaws.com"
  source_arn    = aws_iot_topic_rule.readings_to_ingest.arn
}

# ---------------------------------------------------------------- Thing + certificate per device

resource "aws_iot_thing" "device" {
  for_each = toset(var.device_ids)

  name = each.key
}

resource "aws_iot_certificate" "device" {
  for_each = toset(var.device_ids)

  # No CSR: AWS generates the key pair + certificate itself
  active = true
}

resource "aws_iot_policy" "device" {
  for_each = toset(var.device_ids)

  name = "device-${each.key}-policy"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ConnectOwnTopic"
        Effect   = "Allow"
        Action   = "iot:Connect"
        Resource = "arn:aws:iot:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:client/${each.key}"
      },
      {
        Sid      = "PublishOwnReadingTopic"
        Effect   = "Allow"
        Action   = "iot:Publish"
        Resource = "arn:aws:iot:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:topic/device/${each.key}/reading"
      },
    ]
  })
}

resource "aws_iot_policy_attachment" "device" {
  for_each = toset(var.device_ids)

  policy = aws_iot_policy.device[each.key].name
  target = aws_iot_certificate.device[each.key].arn
}

# Bind each certificate to its thing so destroy detaches them in order.
resource "aws_iot_thing_principal_attachment" "device" {
  for_each = toset(var.device_ids)

  thing     = aws_iot_thing.device[each.key].name
  principal = aws_iot_certificate.device[each.key].arn
}

# Write certificates out to simulator/certs/<device>/ for the simulator (3 files)
resource "local_file" "cert" {
  for_each = toset(var.device_ids)

  content  = aws_iot_certificate.device[each.key].certificate_pem
  filename = "${path.module}/../../../simulator/certs/${each.key}/certificate.pem.crt"
}

resource "local_file" "key" {
  for_each = toset(var.device_ids)

  content         = aws_iot_certificate.device[each.key].private_key
  filename        = "${path.module}/../../../simulator/certs/${each.key}/private.pem.key"
  file_permission = "0600"
}

resource "local_file" "ca" {
  for_each = toset(var.device_ids)

  content  = data.http.amazon_root_ca1.response_body
  filename = "${path.module}/../../../simulator/certs/${each.key}/AmazonRootCA1.pem"
}

# ---------------------------------------------------------------- CloudWatch logging

resource "aws_iam_role" "iot_logging" {
  name = "skab-iot-logging-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "iot.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "iot_logging" {
  role       = aws_iam_role.iot_logging.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSIoTLogging"
}

resource "aws_iot_logging_options" "this" {
  default_log_level = "WARN"
  role_arn          = aws_iam_role.iot_logging.arn

  depends_on = [aws_iam_role_policy_attachment.iot_logging]
}

# ---------------------------------------------------------------- Data sources

data "aws_region" "current" {}

data "aws_caller_identity" "current" {}

# ---------------------------------------------------------------- Variables / Outputs

variable "device_ids" {
  description = "Virtual device list"
  type        = list(string)
}

variable "ingest_function_name" {
  type = string
}

variable "ingest_function_arn" {
  type = string
}

output "endpoint" {
  description = "MQTT ATS endpoint for the simulator"
  value       = data.aws_iot_endpoint.current.endpoint_address
}
