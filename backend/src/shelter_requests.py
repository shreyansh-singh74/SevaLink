"""API Gateway handler for simulated shelter request records."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


PRIORITIES = {"CRITICAL", "HIGH", "MEDIUM"}
STATUSES = {"PENDING", "PARTIALLY_FULFILLED", "FULFILLED"}
HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
}

_TABLE = None


class InputError(ValueError):
    """A client request failed validation."""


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


def _table():
    """Create the DynamoDB handle lazily so module import has no side effects."""
    global _TABLE
    if _TABLE is None:
        import boto3

        table_name = os.environ.get("SHELTER_REQUESTS_TABLE")
        if not table_name:
            raise RuntimeError("SHELTER_REQUESTS_TABLE is not configured")
        _TABLE = boto3.resource("dynamodb").Table(table_name)
    return _TABLE


def _body(event):
    raw = event.get("body")
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        raise InputError("Request body must be a JSON object")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise InputError("Request body must be valid JSON") from error
    if not isinstance(value, dict):
        raise InputError("Request body must be a JSON object")
    return value


def _required_text(body, field):
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"'{field}' must be a non-empty string")
    return value.strip()


def _positive_integer(value, field):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InputError(f"'{field}' must be a positive integer")
    return value


def _coordinate(value, field, minimum, maximum):
    if isinstance(value, bool):
        raise InputError(f"'{field}' must be a number")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise InputError(f"'{field}' must be a number") from error
    if not number.is_finite() or number < minimum or number > maximum:
        raise InputError(f"'{field}' is outside its valid range")
    return number


def _priority(value):
    if not isinstance(value, str):
        raise InputError("'priority' must be CRITICAL, HIGH, or MEDIUM")
    value = value.upper()
    if value not in PRIORITIES:
        raise InputError("'priority' must be CRITICAL, HIGH, or MEDIUM")
    return value


def _status(value):
    if not isinstance(value, str):
        raise InputError("'status' must be PENDING, PARTIALLY_FULFILLED, or FULFILLED")
    value = value.upper()
    if value not in STATUSES:
        raise InputError("'status' must be PENDING, PARTIALLY_FULFILLED, or FULFILLED")
    return value


def _request_id(event):
    path_params = event.get("pathParameters") or {}
    request_id = path_params.get("id")
    if not isinstance(request_id, str) or not request_id.strip():
        raise InputError("A shelter request ID is required")
    return request_id.strip()


def _method(event):
    method = event.get("httpMethod")
    if not method:
        method = (event.get("requestContext") or {}).get("http", {}).get("method")
    return str(method or "").upper()


def _list_requests(table):
    items = []
    scan_args = {"ConsistentRead": True}
    while True:
        page = table.scan(**scan_args)
        items.extend(page.get("Items", []))
        last_key = page.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_args["ExclusiveStartKey"] = last_key
    return items


def validate_terms(item, body):
    if "confirmedBy" in body:
        item["confirmedBy"] = _required_text(body, "confirmedBy")
        if not body.get("confirmedAt") or len(item["confirmedBy"]) > 60:
            raise InputError("Include confirmation time and a role of at most 60 characters")
    if "minimumLoad" in body:
        item["minimumLoad"] = _positive_integer(body["minimumLoad"], "minimumLoad")
        if item["minimumLoad"] > item["quantity"]:
            raise InputError("Minimum load exceeds requested blankets")
    for field in ("receivingUntil", "confirmedAt"):
        if field not in body:
            continue
        try:
            stamp = datetime.fromisoformat(body[field])
            if stamp.tzinfo is None:
                raise ValueError()
        except (TypeError, ValueError):
            raise InputError("Provide a date and time with a time zone")
        if field == "confirmedAt" and stamp > datetime.now(timezone.utc):
            raise InputError("Confirmation cannot be in the future")
        if field == "receivingUntil" and stamp <= datetime.now(timezone.utc):
            raise InputError("Receiving deadline must be in the future")
        item[field] = stamp.astimezone(timezone.utc).isoformat(timespec="seconds")


def _create_request(table, body):
    if "latitude" not in body or "longitude" not in body:
        raise InputError("Approximate latitude and longitude are required")
    item = {
        "id": str(uuid.uuid4()),
        "name": _required_text(body, "name"),
        "location": _required_text(body, "location"),
        "quantity": _positive_integer(body.get("quantity"), "quantity"),
        "priority": _priority(body.get("priority", "MEDIUM")),
        "latitude": _coordinate(body["latitude"], "latitude", -90, 90),
        "longitude": _coordinate(body["longitude"], "longitude", -180, 180),
        "status": "PENDING",
        "version": 1,
        "dataOrigin": "SIMULATED",
    }
    validate_terms(item, body)
    table.put_item(
        Item=item,
        ConditionExpression="attribute_not_exists(id)",
    )
    return item


def archive_status(item, body):
    if set(body) != {"archived", "expectedVersion"} or type(body["archived"]) is not bool:
        raise InputError("Choose a shelter and refresh its version before removing or restoring it.")
    _positive_integer(body["expectedVersion"], "expectedVersion")
    if item.get("allocatedQuantity", 0):
        raise InputError("This shelter has allocated blankets.")
    if (item.get("status") == "ARCHIVED") == body["archived"]:
        raise InputError("Shelter status changed. Refresh the map.")
    return "ARCHIVED" if body["archived"] else "PENDING"


def _update_request(table, request_id, body):
    current_response = table.get_item(
        Key={"id": request_id},
        ConsistentRead=True,
    )
    current = current_response.get("Item")
    if current is None:
        return _response(404, {"error": "Shelter request not found"})

    supported_fields = {
        "name", "location", "quantity", "priority", "latitude",
        "longitude", "expectedVersion", "archived",
    }
    unknown_fields = set(body) - supported_fields
    if unknown_fields:
        raise InputError("Request contains unsupported fields")
    if not (set(body) & (supported_fields - {"expectedVersion"})):
        raise InputError("Provide at least one field to update")

    current_version = int(current.get("version", 1))
    client_version = body.get("expectedVersion")
    if client_version is not None:
        _positive_integer(client_version, "expectedVersion")
        if client_version != current_version:
            return _response(409, {"error": "Shelter request changed; refresh and try again"})

    new_quantity = (
        _positive_integer(body["quantity"], "quantity")
        if "quantity" in body else int(current["quantity"])
    )
    if new_quantity < int(current.get("allocatedQuantity", 0)):
        raise InputError("Quantity cannot be lower than already allocated blankets")
    allocated_quantity = int(current.get("allocatedQuantity", 0))
    if allocated_quantity == new_quantity:
        next_status = "FULFILLED"
    elif allocated_quantity > 0:
        next_status = "PARTIALLY_FULFILLED"
    else:
        next_status = "PENDING"

    if "archived" in body or current.get("status") == "ARCHIVED":
        next_status = archive_status(current, body)

    updated = {
        "name": _required_text(body, "name") if "name" in body else current["name"],
        "location": _required_text(body, "location") if "location" in body else current["location"],
        "quantity": new_quantity,
        "priority": _priority(body["priority"]) if "priority" in body else current.get("priority", "MEDIUM"),
        "latitude": _coordinate(body["latitude"], "latitude", -90, 90) if "latitude" in body else current.get("latitude", Decimal("0")),
        "longitude": _coordinate(body["longitude"], "longitude", -180, 180) if "longitude" in body else current.get("longitude", Decimal("0")),
        "status": next_status,
        "version": current_version + 1,
        "dataOrigin": current.get("dataOrigin", "SIMULATED"),
    }

    expression_names = {
        "#name": "name",
        "#location": "location",
        "#quantity": "quantity",
        "#priority": "priority",
        "#latitude": "latitude",
        "#longitude": "longitude",
        "#status": "status",
        "#version": "version",
        "#dataOrigin": "dataOrigin",
    }
    expression_values = {
        ":name": updated["name"],
        ":location": updated["location"],
        ":quantity": updated["quantity"],
        ":priority": updated["priority"],
        ":latitude": updated["latitude"],
        ":longitude": updated["longitude"],
        ":status": updated["status"],
        ":newVersion": updated["version"],
        ":dataOrigin": updated["dataOrigin"],
    }
    update_expression = (
        "SET #name = :name, #location = :location, #quantity = :quantity, "
        "#priority = :priority, #latitude = :latitude, #longitude = :longitude, "
        "#status = :status, #version = :newVersion, #dataOrigin = :dataOrigin"
    )
    if "version" in current:
        condition_expression = "#version = :oldVersion"
        expression_values[":oldVersion"] = current["version"]
    else:
        condition_expression = "attribute_not_exists(#version)"

    try:
        result = table.update_item(
            Key={"id": request_id},
            UpdateExpression=update_expression,
            ConditionExpression=condition_expression,
            ExpressionAttributeNames=expression_names,
            ExpressionAttributeValues=expression_values,
            ReturnValues="ALL_NEW",
        )
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code")
        if code == "ConditionalCheckFailedException":
            return _response(409, {"error": "Shelter request changed; refresh and try again"})
        raise

    return _response(200, result.get("Attributes", updated))


def handler(event, context):
    """Handle shelter-request reads and writes through API Gateway."""
    method = _method(event)
    try:
        table = _table()
        if method == "GET":
            path_params = event.get("pathParameters") or {}
            if not path_params.get("id"):
                return _response(200, {"shelterRequests": _list_requests(table)})
            request_id = _request_id(event)
            result = table.get_item(Key={"id": request_id}, ConsistentRead=True)
            item = result.get("Item")
            if item is None:
                return _response(404, {"error": "Shelter request not found"})
            return _response(200, item)

        if method == "POST":
            item = _create_request(table, _body(event))
            return _response(201, item)

        if method == "PUT":
            request_id = _request_id(event)
            return _update_request(table, request_id, _body(event))

        return _response(405, {"error": "Method not allowed"})
    except InputError as error:
        return _response(400, {"error": str(error)})
    except Exception as error:
        # Keep details in CloudWatch without returning implementation or table data.
        print(f"Shelter request handler failed: {type(error).__name__}")
        return _response(500, {"error": "Could not process shelter request"})
