# Module: Lambda - FR-03..FR-08, FR-12; NFR-03, NFR-07
# TODO:
#   aws_lambda_function    : ingest (tu lambdas/ingest), query (lambdas/query), retrain (lambdas/retrain)
#   aws_iam_role           : execution role least-privilege cho tung ham
#     ingest : dynamodb:PutItem/UpdateItem, s3:PutObject (raw + quarantine), sns:Publish, s3:GetObject (model)
#     query  : dynamodb:Query/Scan/GetItem
#     retrain: s3:GetObject/PutObject (raw + model)
#   aws_lambda_function_event_invoke_config : on-failure destination (NFR-07)
#   aws_lambda_permission  : cho IoT rule va API Gateway invoke
