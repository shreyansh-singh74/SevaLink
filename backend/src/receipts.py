"""Single-use, assignment-scoped receiver links. No assignment list on this API."""
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

table = boto3.resource("dynamodb").Table(os.environ["ASSIGNMENTS_TABLE"])


def reply(status, **fields):
    return {"statusCode": status, "headers": {"Content-Type": "application/json",
            "Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps(fields)}


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


def handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    remote = bool(http)
    if remote and http.get("method") == "GET":
        return {"statusCode": 200, "headers": {"Content-Type": "text/html; charset=utf-8",
                "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"},
                "body": Path(__file__).with_name("receive.html").read_text()}
    try:
        data = json.loads(event.get("body") or "{}")
        if not isinstance(data, dict):
            raise ValueError()
    except ValueError:
        return reply(400, error="Invalid receipt data.")
    task = data.get("id") if remote else (event.get("pathParameters") or {}).get("id")
    if not isinstance(task, str) or not task.startswith("as-") or len(task) > 80:
        return reply(400, error="Invalid pickup.")
    now = int(time.time())
    try:
        if not remote and event["path"].endswith("/receipt-code"):
            code = secrets.token_urlsafe(24)
            table.update_item(Key={"id": task},
                UpdateExpression="SET receiptDigest = :digest, receiptExpiry = :expiry",
                ConditionExpression="#s = :delivered AND attribute_not_exists(receiptAt)",
                ExpressionAttributeNames={"#s":"status"},
                ExpressionAttributeValues={":digest":digest(code), ":expiry":now+1800, ":delivered":"DELIVERED"})
            return reply(201, code=code, expiresAt=now+1800)
        code = data.get("code")
        if not isinstance(code, str) or len(code) != 32:
            return reply(403, error="Invalid receipt code.")
        row = table.get_item(Key={"id": task}, ConsistentRead=True).get("Item", {})
        if (not hmac.compare_digest(row.get("receiptDigest", ""), digest(code))
                or row.get("receiptExpiry", 0) <= now or row.get("status") != "DELIVERED"):
            return reply(403, error="Receipt link expired, replaced or already used.")
        if remote and data.get("preview") is True:
            return reply(200, shelter=row["shelterName"], quantity=int(row["quantity"]), version=int(row["version"]))
        count = data.get("receivedQuantity")
        if type(count) is not int or not 0 <= count <= row["quantity"] or type(data.get("expectedVersion")) is not int:
            return reply(400, error="Check the count and reload the receipt.")
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        table.update_item(Key={"id": task},
            UpdateExpression=("SET receivedQuantity = :count, receiptAt = :stamp, receiptSource = :source, "
                              "#v = #v + :one REMOVE receiptDigest, receiptExpiry"),
            ConditionExpression=("#s = :delivered AND #v = :version AND receiptDigest = :digest "
                                 "AND receiptExpiry > :now AND attribute_not_exists(receiptAt)"),
            ExpressionAttributeNames={"#v":"version","#s":"status"},
            ExpressionAttributeValues={":version":data["expectedVersion"], ":delivered":"DELIVERED",
                ":digest":digest(code), ":now":now, ":count":count, ":stamp":timestamp, ":one":1,
                ":source":"LINK" if remote else "COORDINATOR"})
        return reply(200, receivedQuantity=count, outstanding=int(row["quantity"])-count, receiptAt=timestamp)
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return reply(409, error="Pickup changed or already confirmed. Refresh and review.")
