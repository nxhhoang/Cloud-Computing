# Module: API Gateway - FR-08 (dac ta docs/API.md)
# TODO:
#   aws_api_gateway_rest_api + resource/method:
#     GET /devices
#     GET /devices/{id}/readings/latest
#     GET /devices/{id}/readings        (from, to, limit, next_token)
#     GET /devices/{id}/anomalies       (from, to, limit, next_token)
#     GET /health
#   aws_api_gateway_integration : lambda proxy -> ham query
#   aws_api_gateway_method_settings : throttling 10 rps, burst 100
#   aws_api_gateway_deployment + stage : dev
# output "base_url" { value = ... }
