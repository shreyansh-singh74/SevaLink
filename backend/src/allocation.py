"""Read current demo records and return a deterministic allocation proposal."""

import json
import logging
import os
from decimal import Decimal

import boto3

from allocation_engine import propose_allocation

logger = logging.getLogger()
logger.setLevel(logging.INFO)

dynamodb = boto3.resource("dynamodb")
collection_points_table = dynamodb.Table(os.environ["COLLECTION_POINTS_TABLE"])
shelter_requests_table = dynamodb.Table(os.environ["SHELTER_REQUESTS_TABLE"])

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
}


def _json_default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Cannot encode {type(value).__name__}")


def _response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": HEADERS,
        "body": json.dumps(payload, default=_json_default),
    }


def _method(event):
    request_context = event.get("requestContext") or {}
    http_context = request_context.get("http") or {}
    return (event.get("httpMethod") or http_context.get("method") or "").upper()


def _scan_all(table):
    """Read every page using strong consistency for the individual table."""
    items = []
    scan_args = {"ConsistentRead": True}
    while True:
        result = table.scan(**scan_args)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            return items
        scan_args["ExclusiveStartKey"] = last_key


def handler(event, context):
    """Return a proposal only; approval and stock reservation are separate steps."""
    method = _method(event)
    if method == "OPTIONS":
        return {"statusCode": 204, "headers": HEADERS, "body": ""}
    if method != "POST":
        return _response(405, {"error": "Method not allowed"})

    try:
        points = _scan_all(collection_points_table)
        requests = _scan_all(shelter_requests_table)
        proposal = propose_allocation(points, requests)
        return _response(200, proposal)
    except Exception as error:
        logger.exception("Allocation proposal failed (%s)", type(error).__name__)
        return _response(500, {"error": "Could not create an allocation proposal"})
