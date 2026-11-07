# Module: Storage - FR-04, FR-06, FR-09
# TODO:
#   aws_dynamodb_table     : readings  (PK device_id, SK ts, TTL 7 ngay)
#                            anomalies (PK device_id, SK ts)
#                            devices   (PK device_id)
#                            - billing_mode = PAY_PER_REQUEST
#   aws_s3_bucket          : skab-raw-<suffix>, skab-model-<suffix> (versioning), skab-dashboard-<suffix>
#   aws_s3_bucket_website_configuration : static hosting cho dashboard
# output "dashboard_url" { value = ... }
