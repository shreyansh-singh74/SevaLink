"""Approve allocation proposals atomically and accept one volunteer claim."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3

from allocation_engine import propose_allocation
from request_change import ChangeConflict, prepare_change

logger = logging.getLogger()
logger.setLevel(logging.INFO)

dynamodb = boto3.resource("dynamodb")
client = dynamodb.meta.client
collection_points_table = dynamodb.Table(os.environ["COLLECTION_POINTS_TABLE"])
shelter_requests_table = dynamodb.Table(os.environ["SHELTER_REQUESTS_TABLE"])
assignments_table = dynamodb.Table(os.environ["ASSIGNMENTS_TABLE"])

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type,Authorization,Idempotency-Key",
}
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,80}$")


class RequestError(ValueError):
    """A safe request validation error."""


def _json_default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Cannot encode {type(value).__name__}")


def _to_dynamo(value):
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: _to_dynamo(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_dynamo(item) for item in value]
    return value


def _response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": HEADERS,
        "body": json.dumps(payload, default=_json_default),
    }


def _method(event):
    context = event.get("requestContext") or {}
    http = context.get("http") or {}
    return str(event.get("httpMethod") or http.get("method") or "").upper()


def _path(event):
    return str(event.get("rawPath") or event.get("path") or "")


def _body(event):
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


def _required_text(body, field, maximum=120):
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise RequestError(f"'{field}' must be a non-empty string")
    value = value.strip()
    if len(value) > maximum:
        raise RequestError(f"'{field}' is too long")
    return value


def _scan_all(table):
    rows = []
    args = {"ConsistentRead": True}
    while True:
        page = table.scan(**args)
        rows.extend(page.get("Items", []))
        last_key = page.get("LastEvaluatedKey")
        if not last_key:
            return rows
        args["ExclusiveStartKey"] = last_key


def _request_idempotency_key(event, body):
    headers = event.get("headers") or {}
    header_key = next(
        (value for name, value in headers.items() if str(name).lower() == "idempotency-key"),
        None,
    )
    key = header_key or body.get("idempotencyKey")
    if not isinstance(key, str) or not IDEMPOTENCY_KEY_RE.fullmatch(key):
        raise RequestError("Provide an idempotencyKey of 8–80 letters, numbers, '_' or '-'")
    return key


def _marker_id(key):
    return f"idempotency#{key}"


def _prior_result(key):
    result = assignments_table.get_item(
        Key={"id": _marker_id(key)},
        ConsistentRead=True,
    ).get("Item")
    if not result:
        return None
    return result.get("result")


def _input_matches(submitted, canonical):
    if not isinstance(submitted, dict):
        return False
    if submitted.get("inputVersions") != canonical.get("inputVersions"):
        return False
    if submitted.get("assignments") != canonical.get("assignments"):
        return False
    return True


def _build_approval_transaction(key, canonical, points, requests):
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    point_by_id = {str(row["id"]): row for row in points}
    request_by_id = {str(row["id"]): row for row in requests}
    allocations_by_point = {}
    allocations_by_request = {}
    approved_rows = []

    for proposed in canonical["assignments"]:
        point_id = proposed["collectionPointId"]
        request_id = proposed["shelterRequestId"]
        quantity = int(proposed["quantity"])
        if point_id not in point_by_id or request_id not in request_by_id or quantity < 1:
            raise RequestError("The proposal contains an invalid assignment")
        allocations_by_point[point_id] = allocations_by_point.get(point_id, 0) + quantity
        allocations_by_request[request_id] = allocations_by_request.get(request_id, 0) + quantity

        request = request_by_id[request_id]
        if quantity < request.get("minimumLoad", 1):
            raise RequestError(f"{request['name']} needs a larger load. Review stock before approval.")
        if request.get("receivingUntil") and datetime.fromisoformat(request["receivingUntil"]) <= datetime.now(timezone.utc):
            raise RequestError(f"Receiving window for {request['name']} has closed.")
        approved_rows.append({
            **{k: request_by_id[request_id][k] for k in ("receivingUntil","minimumLoad","confirmedAt","confirmedBy")
               if k in request_by_id[request_id]},
            "id": f"as-{uuid.uuid4().hex[:20]}",
            "collectionPointId": point_id,
            "collectionPointName": proposed["collectionPointName"],
            "shelterRequestId": request_id,
            "shelterName": proposed["shelterName"],
            "quantity": quantity,
            "priority": proposed["priority"],
            "distanceKm": proposed["distanceKm"],
            "status": "OPEN",
            "version": 1,
            "dataOrigin": "SIMULATED",
            "createdAt": now,
        })

    if not approved_rows:
        raise RequestError("There is no allocatable stock to approve")

    input_versions = canonical["inputVersions"]
    operations = []
    for point_id, quantity in sorted(allocations_by_point.items()):
        point = point_by_id[point_id]
        point_version = int(input_versions["collectionPoints"][point_id])
        stock_field = "usableInventory" if "usableInventory" in point else "inventory"
        condition = "#version = :expectedVersion AND #stock >= :quantity"
        values = {
            ":quantity": quantity,
            ":expectedVersion": point_version,
            ":newVersion": point_version + 1,
        }
        if "version" not in point:
            condition = (
                "attribute_not_exists(#version) AND :expectedVersion = :firstVersion "
                "AND #stock >= :quantity"
            )
            values[":firstVersion"] = 1
        operations.append({
            "Update": {
                "TableName": collection_points_table.name,
                "Key": {"id": point_id},
                "UpdateExpression": "SET #stock = #stock - :quantity, #version = :newVersion",
                "ConditionExpression": condition,
                "ExpressionAttributeNames": {"#stock": stock_field, "#version": "version"},
                "ExpressionAttributeValues": values,
            }
        })

    # Rows which received no allocation still influence whether this was the
    # best plan. Guard their scanned snapshot in this same transaction so a
    # concurrent edit to an unused point/request cannot silently stale the plan.
    for point_id, point in sorted(point_by_id.items()):
        if point_id in allocations_by_point:
            continue
        stock_field = "usableInventory" if "usableInventory" in point else "inventory"
        stock_snapshot = int(point.get(stock_field, 0))
        names = {"#version": "version", "#stock": stock_field}
        values = {}
        stock_condition = "#stock = :stockSnapshot"
        if stock_field in point:
            values[":stockSnapshot"] = stock_snapshot
        else:
            stock_condition = "attribute_not_exists(#stock)"
        if "version" in point:
            condition = f"#version = :expectedVersion AND {stock_condition}"
            values[":expectedVersion"] = int(point.get("version", 1))
        else:
            condition = f"attribute_not_exists(#version) AND {stock_condition}"
        operations.append({
            "ConditionCheck": {
                "TableName": collection_points_table.name,
                "Key": {"id": point_id},
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        })

    for request_id, quantity in sorted(allocations_by_request.items()):
        request = request_by_id[request_id]
        request_version = int(input_versions["shelterRequests"][request_id])
        requested = int(request.get("quantity", 0))
        previously_allocated = int(request.get("allocatedQuantity", 0))
        next_allocated = previously_allocated + quantity
        if next_allocated > requested:
            raise RequestError("The proposal exceeds the remaining shelter request")
        next_status = "FULFILLED" if next_allocated == requested else "PARTIALLY_FULFILLED"
        if "version" in request:
            version_condition = "#version = :expectedVersion"
        else:
            version_condition = (
                "attribute_not_exists(#version) AND :expectedVersion = :firstVersion"
            )
        values = {
            ":quantity": quantity,
            ":zero": 0,
            ":newStatus": next_status,
            ":expectedVersion": request_version,
            ":newVersion": request_version + 1,
            ":pending": "PENDING",
            ":partial": "PARTIALLY_FULFILLED",
            ":nextAllocated": next_allocated,
        }
        if "version" not in request:
            values[":firstVersion"] = 1
        eligible_status = "(#status = :pending OR #status = :partial OR attribute_not_exists(#status))"
        operations.append({
            "Update": {
                "TableName": shelter_requests_table.name,
                "Key": {"id": request_id},
                "UpdateExpression": (
                    "SET #allocated = if_not_exists(#allocated, :zero) + :quantity, "
                    "#status = :newStatus, #version = :newVersion"
                ),
                "ConditionExpression": (
                    f"{version_condition} AND {eligible_status} "
                    "AND #quantity >= :nextAllocated"
                ),
                "ExpressionAttributeNames": {
                    "#allocated": "allocatedQuantity",
                    "#status": "status",
                    "#version": "version",
                    "#quantity": "quantity",
                },
                "ExpressionAttributeValues": values,
            }
        })

    for request_id, request in sorted(request_by_id.items()):
        if request_id in allocations_by_request:
            continue
        names = {
            "#version": "version",
            "#quantity": "quantity",
            "#status": "status",
            "#allocated": "allocatedQuantity",
        }
        values = {}
        if "quantity" in request:
            values[":quantitySnapshot"] = int(request.get("quantity", 0))
            conditions = ["#quantity = :quantitySnapshot"]
        else:
            conditions = ["attribute_not_exists(#quantity)"]
        if "version" in request:
            conditions.insert(0, "#version = :expectedVersion")
            values[":expectedVersion"] = int(request.get("version", 1))
        else:
            conditions.insert(0, "attribute_not_exists(#version)")
        if "status" in request:
            conditions.append("#status = :statusSnapshot")
            values[":statusSnapshot"] = request["status"]
        else:
            conditions.append("attribute_not_exists(#status)")
        if "allocatedQuantity" in request:
            conditions.append("#allocated = :allocatedSnapshot")
            values[":allocatedSnapshot"] = int(request.get("allocatedQuantity", 0))
        else:
            conditions.append("attribute_not_exists(#allocated)")
        operations.append({
            "ConditionCheck": {
                "TableName": shelter_requests_table.name,
                "Key": {"id": request_id},
                "ConditionExpression": " AND ".join(conditions),
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        })

    result = {
        "approved": True,
        "idempotencyKey": key,
        "approvedAt": now,
        "assignments": approved_rows,
        "dataOrigin": "SIMULATED",
    }
    marker = {
        "id": _marker_id(key),
        "recordType": "IDEMPOTENCY",
        "idempotencyKey": key,
        "approvedAt": now,
        "result": result,
    }
    operations.insert(0, {
        "Put": {
            "TableName": assignments_table.name,
            "Item": _to_dynamo(marker),
            "ConditionExpression": "attribute_not_exists(id)",
        }
    })
    for row in approved_rows:
        operations.append({
            "Put": {
                "TableName": assignments_table.name,
                "Item": _to_dynamo(row),
                "ConditionExpression": "attribute_not_exists(id)",
            }
        })
    return operations, result


def _approve(event, body):
    key = _request_idempotency_key(event, body)
    previous = _prior_result(key)
    if previous is not None:
        return _response(200, {**previous, "idempotentReplay": True})

    proposal = body.get("proposal")
    if not isinstance(proposal, dict):
        raise RequestError("'proposal' must be the allocation proposal shown to the coordinator")

    points = _scan_all(collection_points_table)
    requests = _scan_all(shelter_requests_table)
    canonical = propose_allocation(points, requests)
    if not _input_matches(proposal, canonical):
        return _response(409, {
            "error": "Stock or shelter requests changed; generate a fresh allocation plan",
            "code": "STALE_PROPOSAL",
        })

    operations, result = _build_approval_transaction(key, canonical, points, requests)
    try:
        client.transact_write_items(TransactItems=operations)
        return _response(201, result)
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code")
        if code in {"TransactionCanceledException", "TransactionConflictException", "ConditionalCheckFailedException"}:
            previous = _prior_result(key)
            if previous is not None:
                return _response(200, {**previous, "idempotentReplay": True})
            return _response(409, {
                "error": "Stock or shelter requests changed during approval; generate a fresh plan",
                "code": "STALE_PROPOSAL",
            })
        raise


def _update_window(request, opened, body):
    """Update only unclaimed loads. A claim racing this review aborts the whole edit."""
    from shelter_requests import InputError, validate_terms
    if body.get("expectedVersion") != request["version"]:
        raise ChangeConflict("Request changed. Review again.")
    fields = {"quantity": int(request["quantity"])}
    try:
        validate_terms(fields, body)
    except InputError as error:
        raise RequestError(str(error)) from error
    del fields["quantity"]
    if not fields:
        raise RequestError("Provide new receiving details.")
    if any(row["quantity"] < fields.get("minimumLoad", 1) for row in opened):
        raise RequestError("An existing open pickup is smaller than the minimum.")
    operations = []
    for table, row in [(shelter_requests_table, request)] + [(assignments_table, r) for r in opened]:
        names = {"#v":"version", **{"#"+k:k for k in fields}}
        values = {":old":row["version"], ":new":row["version"]+1, **{":"+k:v for k,v in fields.items()}}
        condition = "#v = :old"
        if table is assignments_table:
            names["#s"] = "status"
            values[":open"] = "OPEN"
            condition += " AND #s = :open"
        operations.append({"Update": {
            "TableName":table.name, "Key":{"id":row["id"]},
            "UpdateExpression":"SET #v = :new, " + ", ".join(f"#{k} = :{k}" for k in fields),
            "ConditionExpression":condition, "ExpressionAttributeNames":names,
            "ExpressionAttributeValues":values,
        }})
    if len(operations) > 100:
        raise RequestError("Too many open pickups for a single edit.")
    try:
        client.transact_write_items(TransactItems=operations)
    except (client.exceptions.TransactionCanceledException, client.exceptions.TransactionConflictException):
        raise ChangeConflict("Pickup changed. Check again.")
    return _response(200, {"updatedOffers":len(opened)})


def _replan(event, body):
    request_id = _required_text(event.get("pathParameters") or {}, "id")
    request = next((row for row in _scan_all(shelter_requests_table)
                    if row["id"] == request_id), None)
    if request is None:
        return _response(404, {"error": "Shelter request not found"})
    rows = _scan_all(assignments_table)
    open_rows = [r for r in rows if r.get("shelterRequestId") == request_id and r.get("status") == "OPEN"]
    versions = body.pop("openVersions", None)
    if versions is not None or os.getenv("VERIFIED_CLAIMS_ONLY") == "true" or body.get("updateWindow"):
        if versions != {r["id"]: r["version"] for r in open_rows}:
            raise ChangeConflict("Pickup quantities changed. Review the remaining loads again.")
    if body.get("updateWindow") is True:
        return _update_window(request, open_rows, body)
    try:
        updated, opened = prepare_change(request, rows, body)
    except ChangeConflict:
        raise
    except ValueError as error:
        raise RequestError(str(error)) from error

    protected = updated["allocatedQuantity"]
    operations = [{"Update": {
        "TableName": shelter_requests_table.name,
        "Key": {"id": request_id},
        "UpdateExpression": (
            "SET #quantity = :quantity, allocatedQuantity = :protected, "
            "#status = :status, #version = :next"
        ),
        "ConditionExpression": "#version = :expected AND allocatedQuantity = :allocated",
        "ExpressionAttributeNames": {"#version": "version", "#quantity": "quantity", "#status": "status"},
        "ExpressionAttributeValues": {
            ":expected": request["version"], ":allocated": request["allocatedQuantity"],
            ":quantity": updated["quantity"], ":protected": protected,
            ":status": updated["status"], ":next": updated["version"],
        },
    }}]

    # A claim after review must abort the entire release, including stock credits.
    credits = {}
    for row in opened:
        source = row["collectionPointId"]
        credits[source] = credits.get(source, 0) + row["quantity"]
        operations.append({"Update": {
            "TableName": assignments_table.name,
            "Key": {"id": row["id"]},
            "UpdateExpression": "SET #status = :cancelled, #version = #version + :one",
            "ConditionExpression": "#status = :open AND #version = :expected",
            "ExpressionAttributeNames": {"#version": "version", "#status": "status"},
            "ExpressionAttributeValues": {
                ":open": "OPEN", ":cancelled": "CANCELLED", ":one": 1, ":expected": row["version"],
            },
        }})

    points = {row["id"]: row for row in _scan_all(collection_points_table)}
    for source, quantity in credits.items():
        point = points.get(source)
        if point is None:
            raise ChangeConflict("Collection point missing. Review the pickups again.")
        field = "usableInventory" if "usableInventory" in point else "inventory"
        operations.append({"Update": {
            "TableName": collection_points_table.name,
            "Key": {"id": source},
            "UpdateExpression": "SET #stock = #stock + :credit, #version = #version + :one",
            "ConditionExpression": "#version = :expected",
            "ExpressionAttributeNames": {"#version": "version", "#stock": field},
            "ExpressionAttributeValues": {":credit": quantity, ":one": 1, ":expected": point["version"]},
        }})

    try:
        client.transact_write_items(TransactItems=operations)
    except (client.exceptions.TransactionCanceledException,
            client.exceptions.TransactionConflictException) as error:
        raise ChangeConflict("Stock or pickups changed. Refresh and review again.") from error
    return _response(200, {
        "request": updated, "releasedQuantity": sum(credits.values()), "protectedQuantity": protected,
    })


def _claim(event, body):
    assignment_id = (event.get("pathParameters") or {}).get("id")
    if not isinstance(assignment_id, str) or not assignment_id.strip():
        raise RequestError("An assignment ID is required")
    volunteer = _required_text(body, "volunteerName", maximum=80)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        result = assignments_table.update_item(
            Key={"id": assignment_id},
            UpdateExpression=(
                "SET #status = :claimed, #volunteer = :volunteer, "
                "#claimedAt = :claimedAt, #version = if_not_exists(#version, :zero) + :one"
            ),
            ConditionExpression="attribute_exists(id) AND #status = :open",
            ExpressionAttributeNames={
                "#status": "status",
                "#volunteer": "volunteerName",
                "#claimedAt": "claimedAt",
                "#version": "version",
            },
            ExpressionAttributeValues={
                ":claimed": "CLAIMED",
                ":open": "OPEN",
                ":volunteer": volunteer,
                ":claimedAt": now,
                ":zero": 0,
                ":one": 1,
            },
            ReturnValues="ALL_NEW",
        )
        return _response(200, result.get("Attributes", {}))
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code")
        if code == "ConditionalCheckFailedException":
            current = assignments_table.get_item(
                Key={"id": assignment_id},
                ConsistentRead=True,
            ).get("Item")
            if current is None or current.get("recordType") == "IDEMPOTENCY":
                return _response(404, {"error": "Assignment not found"})
            return _response(409, {
                "error": "This pickup is no longer open",
                "code": "CANCELLED" if current.get("status") == "CANCELLED" else "ALREADY_CLAIMED",
            })
        raise


def _reopen(event, body):
    """Return a legacy name-only reservation to the verified volunteer queue."""
    assignment_id = _required_text(event.get("pathParameters") or {}, "id")
    version = body.get("expectedVersion")
    if type(version) is not int or not 1 <= version <= 2**53 - 1:
        raise RequestError("'expectedVersion' must be a positive integer")
    try:
        result = assignments_table.update_item(
            Key={"id": assignment_id},
            UpdateExpression=(
                "SET #status = :open, #version = :next, reopenedAt = :now "
                "REMOVE volunteerName, claimedAt"
            ),
            ConditionExpression=(
                "#status = :claimed AND #version = :expected "
                "AND attribute_exists(volunteerName) AND attribute_not_exists(volunteerId) "
                "AND attribute_not_exists(pickedUpAt) AND attribute_not_exists(deliveredAt)"
            ),
            ExpressionAttributeNames={"#status": "status", "#version": "version"},
            ExpressionAttributeValues={
                ":claimed": "CLAIMED", ":open": "OPEN", ":expected": version,
                ":next": version + 1, ":now": datetime.now(timezone.utc).isoformat(),
            },
            ReturnValues="ALL_NEW",
        )
    except client.exceptions.ConditionalCheckFailedException:
        return _response(409, {
            "error": "Only unchanged name-only claims can be reopened. Refresh the pickup list.",
            "code": "REOPEN_CONFLICT",
        })
    return _response(200, result["Attributes"])


def _list_assignments():
    rows = _scan_all(assignments_table)
    rows = [row for row in rows if row.get("recordType") != "IDEMPOTENCY"]
    for row in rows:
        for field in ("receiptDigest", "receiptExpiry", "lastBotUpdate"):
            row.pop(field, None)
    rows.sort(key=lambda row: (str(row.get("createdAt", "")), str(row.get("id", ""))))
    return _response(200, {"assignments": rows, "dataOrigin": "SIMULATED"})


def handler(event, context):
    """Handle allocation approval and single-winner volunteer claim routes."""
    method = _method(event)
    if method == "OPTIONS":
        return {"statusCode": 204, "headers": HEADERS, "body": ""}
    path = _path(event).rstrip("/")
    try:
        if method == "GET" and path.endswith("/assignments"):
            return _list_assignments()
        if method != "POST":
            return _response(405, {"error": "Method not allowed"})
        body = _body(event)
        if path.endswith("/allocation-approvals"):
            return _approve(event, body)
        if path.endswith("/replan"):
            return _replan(event, body)
        if path.endswith("/reopen"):
            return _reopen(event, body)
        if path.endswith("/claim"):
            if os.getenv("VERIFIED_CLAIMS_ONLY") == "true":
                return _response(403, {"error": "Use your linked Telegram account to claim this pickup."})
            return _claim(event, body)
        return _response(404, {"error": "Route not found"})
    except ChangeConflict as error:
        return _response(409, {"error": str(error), "code": "CHANGE_CONFLICT"})
    except RequestError as error:
        return _response(400, {"error": str(error)})
    except Exception as error:
        logger.exception("Assignment workflow failed (%s)", type(error).__name__)
        return _response(500, {"error": "Could not process assignment workflow"})
