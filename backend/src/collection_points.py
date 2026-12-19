"""API Gateway handler for simulated blanket collection points."""

import base64
import json
import logging
import os
import uuid
from decimal import Decimal, InvalidOperation

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(os.environ["COLLECTION_POINTS_TABLE"])

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
}


class RequestError(ValueError):
    """A safe validation error that can be returned to the caller."""


def _response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": HEADERS,
        "body": json.dumps(payload, default=_json_default),
    }


def _json_default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Cannot encode {type(value).__name__}")


def _request_body(event):
    raw = event.get("body")
    if raw in (None, ""):
        return {}
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(raw, validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise RequestError("Request body must be valid JSON") from error
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as error:
        raise RequestError("Request body must be valid JSON") from error
    if not isinstance(value, dict):
        raise RequestError("Request body must be a JSON object")
    return value


def _required_text(body, field):
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise RequestError(f"'{field}' must be a non-empty string")
    return value.strip()


def _inventory_count(value, field="inventory"):
    if isinstance(value, bool) or not isinstance(value, int):
        raise RequestError(f"'{field}' must be a whole number")
    if value < 0:
        raise RequestError(f"'{field}' cannot be negative")
    return value


def _coordinate(value, field, minimum, maximum):
    if isinstance(value, bool):
        raise RequestError(f"'{field}' must be a number")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise RequestError(f"'{field}' must be a number") from error
    if not number.is_finite() or number < minimum or number > maximum:
        raise RequestError(f"'{field}' must be between {minimum} and {maximum}")
    return number


def _coordinates(body, current=None):
    current = current or {}
    latitude_value = body.get("latitude", current.get("latitude", 0))
    longitude_value = body.get("longitude", current.get("longitude", 0))
    return (
        _coordinate(latitude_value, "latitude", Decimal("-90"), Decimal("90")),
        _coordinate(longitude_value, "longitude", Decimal("-180"), Decimal("180")),
    )


def _method(event):
    request_context = event.get("requestContext") or {}
    http_context = request_context.get("http") or {}
    return event.get("httpMethod") or http_context.get("method", "")


def _path_id(event):
    return (event.get("pathParameters") or {}).get("id")


def _conditional_failure(error):
    details = getattr(error, "response", {}) or {}
    code = details.get("Error", {}).get("Code")
    return code in {"ConditionalCheckFailedException", "TransactionConflictException"}


def _list_collection_points():
    items = []
    scan_args = {"ConsistentRead": True}
    while True:
        result = table.scan(**scan_args)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            return _response(200, {"collectionPoints": items})
        scan_args["ExclusiveStartKey"] = last_key


def _get_collection_point(point_id):
    result = table.get_item(Key={"id": point_id}, ConsistentRead=True)
    item = result.get("Item")
    if item is None:
        return _response(404, {"error": "Collection point not found"})
    return _response(200, item)


def _create_collection_point(body):
    inventory = _inventory_count(body.get("inventory", 0))
    if "latitude" not in body or "longitude" not in body:
        raise RequestError("Approximate latitude and longitude are required")
    latitude, longitude = _coordinates(body)
    item = {
        "id": f"cp-{uuid.uuid4().hex[:12]}",
        "name": _required_text(body, "name"),
        "location": _required_text(body, "location"),
        "inventory": inventory,
        "latitude": latitude,
        "longitude": longitude,
        "version": 1,
        "dataOrigin": "SIMULATED",
    }
    table.put_item(
        Item=item,
        ConditionExpression="attribute_not_exists(id)",
    )
    return _response(201, item)


def _update_collection_point(point_id, body):
    current_result = table.get_item(Key={"id": point_id}, ConsistentRead=True)
    current = current_result.get("Item")
    if current is None:
        return _response(404, {"error": "Collection point not found"})

    current_version = int(current.get("version", 1))
    requested_version = body.get("expectedVersion")
    if requested_version is not None:
        if isinstance(requested_version, bool) or not isinstance(requested_version, int):
            raise RequestError("'expectedVersion' must be a whole number")
        if requested_version != current_version:
            return _response(409, {"error": "Collection point changed; refresh and try again"})

    updated = dict(current)
    if "name" in body:
        updated["name"] = _required_text(body, "name")
    if "location" in body:
        updated["location"] = _required_text(body, "location")
    if "inventory" in body:
        updated["inventory"] = _inventory_count(body["inventory"])
    updated["latitude"], updated["longitude"] = _coordinates(body, current)
    updated["version"] = current_version + 1
    updated.setdefault("dataOrigin", "SIMULATED")

    names = {"#version": "version"}
    values = {":expected_version": current_version}
    condition = "#version = :expected_version"
    if "version" not in current:
        condition = "attribute_not_exists(#version)"
        values = {}

    table.put_item(
        Item=updated,
        ConditionExpression=condition,
        ExpressionAttributeNames=names,
        **({"ExpressionAttributeValues": values} if values else {}),
    )
    return _response(200, updated)


def handler(event, context):
    """Handle collection-point list, create, read, and version-safe update."""
    method = _method(event).upper()
    point_id = _path_id(event)

    if method == "OPTIONS":
        return {"statusCode": 204, "headers": HEADERS, "body": ""}

    try:
        if method == "GET" and point_id:
            return _get_collection_point(point_id)
        if method == "GET":
            return _list_collection_points()
        if method == "POST" and not point_id:
            return _create_collection_point(_request_body(event))
        if method == "PUT" and point_id:
            return _update_collection_point(point_id, _request_body(event))
        if method in {"POST", "PUT"}:
            return _response(400, {"error": "Collection point ID is required for this request"})
        return _response(405, {"error": "Method not allowed"})
    except RequestError as error:
        return _response(400, {"error": str(error)})
    except Exception as error:
        if _conditional_failure(error):
            return _response(409, {"error": "Collection point changed; refresh and try again"})
        logger.exception("Collection point request failed")
        return _response(500, {"error": "Could not process collection point request"})
