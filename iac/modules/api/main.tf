# Module: API Gateway
# REST API with GET routes, CORS (OPTIONS mock + headers from the query Lambda),
# throttling at 10 rps / burst 100, stage dev.

data "aws_region" "current" {}

resource "aws_api_gateway_rest_api" "this" {
  name        = "skab-api"
  description = "REST API for the dashboard"
}

# ---------------------------------------------------------------- Resources

resource "aws_api_gateway_resource" "devices" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  parent_id   = aws_api_gateway_rest_api.this.root_resource_id
  path_part   = "devices"
}

resource "aws_api_gateway_resource" "device_id" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  parent_id   = aws_api_gateway_resource.devices.id
  path_part   = "{id}"
}

resource "aws_api_gateway_resource" "readings" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  parent_id   = aws_api_gateway_resource.device_id.id
  path_part   = "readings"
}

resource "aws_api_gateway_resource" "readings_latest" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  parent_id   = aws_api_gateway_resource.readings.id
  path_part   = "latest"
}

resource "aws_api_gateway_resource" "anomalies" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  parent_id   = aws_api_gateway_resource.device_id.id
  path_part   = "anomalies"
}

resource "aws_api_gateway_resource" "health" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  parent_id   = aws_api_gateway_rest_api.this.root_resource_id
  path_part   = "health"
}

# Resources with a GET method
locals {
  get_resources = {
    devices   = aws_api_gateway_resource.devices.id
    readings  = aws_api_gateway_resource.readings.id
    latest    = aws_api_gateway_resource.readings_latest.id
    anomalies = aws_api_gateway_resource.anomalies.id
    health    = aws_api_gateway_resource.health.id
  }
}

# ---------------------------------------------------------------- GET (Lambda proxy)

resource "aws_api_gateway_method" "get" {
  for_each = local.get_resources

  rest_api_id   = aws_api_gateway_rest_api.this.id
  resource_id   = each.value
  http_method   = "GET"
  authorization = "NONE" # public-read API
}

resource "aws_api_gateway_integration" "get" {
  for_each = local.get_resources

  rest_api_id             = aws_api_gateway_rest_api.this.id
  resource_id             = each.value
  http_method             = aws_api_gateway_method.get[each.key].http_method
  type                    = "AWS_PROXY"
  integration_http_method = "POST" # Lambda invoke is always POST
  uri                     = "arn:aws:apigateway:${data.aws_region.current.name}:lambda:path/2015-03-31/functions/${var.function_arn}/invocations"
}

resource "aws_lambda_permission" "api_invoke_query" {
  statement_id  = "api-invoke-query"
  action        = "lambda:InvokeFunction"
  function_name = var.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.this.execution_arn}/${var.stage}/GET/*"
}

# ---------------------------------------------------------------- OPTIONS (CORS preflight)

resource "aws_api_gateway_method" "options" {
  for_each = local.get_resources

  rest_api_id   = aws_api_gateway_rest_api.this.id
  resource_id   = each.value
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "options" {
  for_each = local.get_resources

  rest_api_id = aws_api_gateway_rest_api.this.id
  resource_id = each.value
  http_method = aws_api_gateway_method.options[each.key].http_method
  type        = "MOCK"

  request_templates = {
    "application/json" = "{\"statusCode\": 204}"
  }
}

resource "aws_api_gateway_method_response" "options" {
  for_each = local.get_resources

  rest_api_id = aws_api_gateway_rest_api.this.id
  resource_id = each.value
  http_method = aws_api_gateway_method.options[each.key].http_method
  status_code = "204"

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
    "method.response.header.Access-Control-Allow-Origin"  = true
  }
}

resource "aws_api_gateway_integration_response" "options" {
  for_each = local.get_resources

  rest_api_id = aws_api_gateway_rest_api.this.id
  resource_id = each.value
  http_method = aws_api_gateway_method.options[each.key].http_method
  status_code = aws_api_gateway_method_response.options[each.key].status_code

  response_parameters = {
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,X-Amz-Date,Authorization,X-Api-Key'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,OPTIONS'"
    "method.response.header.Access-Control-Allow-Origin"  = "'*'"
  }

  depends_on = [aws_api_gateway_integration.options]
}

# ---------------------------------------------------------------- Deployment + stage

resource "aws_api_gateway_deployment" "this" {
  rest_api_id = aws_api_gateway_rest_api.this.id

  # redeploy whenever routes/integrations change
  triggers = {
    redeployment = sha1(jsonencode([
      aws_api_gateway_integration.get,
      aws_api_gateway_integration.options,
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "this" {
  rest_api_id   = aws_api_gateway_rest_api.this.id
  deployment_id = aws_api_gateway_deployment.this.id
  stage_name    = var.stage
}

resource "aws_api_gateway_method_settings" "all" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  stage_name  = aws_api_gateway_stage.this.stage_name
  method_path = "*/*"

  settings {
    # Throttle: 10 requests/second, burst 100
    throttling_rate_limit  = 10
    throttling_burst_limit = 100
    metrics_enabled        = true
  }
}

# ---------------------------------------------------------------- Variables / Outputs

variable "stage" {
  description = "API Gateway stage name"
  type        = string
  default     = "dev"
}

variable "function_name" {
  type = string
}

variable "function_arn" {
  type = string
}

output "base_url" {
  description = "https://<api-id>.execute-api.<region>.amazonaws.com/<stage>"
  value       = aws_api_gateway_stage.this.invoke_url
}
