# Module: IoT Core - FR-01, FR-02
# TODO:
#   aws_iot_thing          : thing cho tung thiet bi ao (dev-01..dev-NN)
#   aws_iot_certificate    : chung chi X.509, active
#   aws_iot_policy         : chi cho phep publish topic device/{id}/reading (NFR-03)
#   aws_iot_topic_rule     : SELECT * FROM 'device/+/reading' -> action invoke lambda ingest
# output "endpoint" { value = data.aws_iot_endpoint.current.endpoint_address }
