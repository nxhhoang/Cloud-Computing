"""Lambda query: REST API doc du lieu cho dashboard (FR-08, dac ta docs/API.md).

Event: proxy event cua API Gateway.
"""

import json

# TODO: client boto3 dynamodb + bien moi truong ten bang


def handler(event, context):
    """Route theo path + query parameters:

    GET /devices                          -> Scan bang devices
    GET /devices/{id}/readings/latest     -> GetItem moi nhat
    GET /devices/{id}/readings            -> Query (from, to, limit, next_token)
    GET /devices/{id}/anomalies           -> Query bang anomalies
    """
    # TODO:
    #   - parse path parameters / query string
    #   - validate: from/to ISO-8601, khoang cach toi da 24h, limit 1..200 (400 neu sai)
    #   - Query DynamoDB theo PK + SK between
    #   - tra JSON {items: [...], next_token}
    #   - loi: 400/404/500 theo bang ma loi trong docs/API.md
    return {"statusCode": 200, "body": json.dumps({"status": "ok"})}
