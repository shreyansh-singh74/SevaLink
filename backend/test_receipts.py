"""Run with uv run --with 'moto[dynamodb]' python backend/test_receipts.py."""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import boto3
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).parent / "src"))


@mock_aws
def run():
    os.environ.update(AWS_DEFAULT_REGION="ap-south-1", ASSIGNMENTS_TABLE="tasks",
                      SHELTER_REQUESTS_TABLE="requests", COLLECTION_POINTS_TABLE="points")
    import assignments
    import receipts

    boto3.client("dynamodb").create_table(
        TableName="tasks", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
    )
    for name, status in (("west", "DELIVERED"), ("east", "DELIVERED"),
                         ("north", "PICKED_UP"), ("central", "OPEN")):
        receipts.table.put_item(Item={"id": "as-" + name, "shelterName": name, "version": 4,
                                     "quantity": 20, "status": status, "volunteerId": "V-DEMO"})

    def read(task="as-west"):
        return receipts.table.get_item(Key={"id": task}, ConsistentRead=True)["Item"]

    def request(status, payload, *, task="as-west", remote=True, issue=False):
        event = {"path": f"/assignments/{task}/" + ("receipt-code" if issue else "receipt"),
                 "pathParameters": {"id": task}, "httpMethod": "POST"}
        if remote:
            event["requestContext"] = {"http": {"method": "POST"}}
            payload = {"id": task, **payload}
        event["body"] = json.dumps(payload)
        response = receipts.handler(event, None)
        assert response["statusCode"] == status, (status, response["statusCode"])
        assert response["headers"]["Cache-Control"] == "no-store"
        return json.loads(response["body"])

    def issue(task="as-west"):
        return request(201, {}, remote=False, issue=True, task=task)

    page = receipts.handler({"requestContext": {"http": {"method": "GET"}}}, None)
    assert page["statusCode"] == 200 and page["headers"]["Referrer-Policy"] == "no-referrer"
    assert "V-DEMO" not in page["body"]
    for task in ("as-north", "as-central", "as-missing"):
        request(409, {}, task=task, remote=False, issue=True)
    request(403, {}, issue=True)  # Public HTTP API cannot mint codes, regardless of path.
    assert "receiptDigest" not in read()
    request(400, {"preview": True}, task="idempotency-marker")
    print("PASS public page, scope and code generation restrictions")

    first = issue()
    issued = issue()
    code = issued["code"]
    before = read()
    assert before["version"] == 4 and before["receiptDigest"] == receipts.digest(code)
    assert code not in str(before)
    listing = assignments.handler({"httpMethod": "GET", "path": "/assignments"}, None)
    assert listing["statusCode"] == 200
    assert "receiptDigest" not in listing["body"] and "receiptExpiry" not in listing["body"]
    assert before["receiptDigest"] not in listing["body"]
    preview = {"code": code, "preview": True}
    request(403, {**preview, "code": first["code"]})
    request(403, preview, task="as-east")
    request(403, {"preview": True})
    request(403, {"preview": True, "code": "x" * 32})
    assert request(200, preview) == {"shelter": "west", "quantity": 20, "version": 4}
    count = {"code": code, "expectedVersion": 4, "receivedQuantity": 17}
    with patch.object(receipts.time, "time", return_value=issued["expiresAt"]):
        request(403, preview)
        request(403, count, remote=False)
    assert read() == before
    print("PASS replacement, private fields, wrong task, minimal preview and expiry")

    for invalid in (-1, 21, True, 2.5, "17", None):
        request(400, {**count, "receivedQuantity": invalid})
    request(400, {**count, "expectedVersion": True})
    request(409, {**count, "expectedVersion": 3})
    assert read() == before
    print("PASS invalid counts and stale write rejection")

    receipt = request(200, count)
    assert receipt["receivedQuantity"] == 17 and receipt["outstanding"] == 3
    after = read()
    assert after["version"] == 5 and after["quantity"] == 20 and after["receivedQuantity"] == 17
    assert after["receiptSource"] == "LINK" and after["receiptAt"] == receipt["receiptAt"]
    assert "receiptDigest" not in after and "receiptExpiry" not in after
    request(403, count)
    request(403, count, remote=False)
    request(409, {}, remote=False, issue=True)
    assert read() == after
    print("PASS partial receipt, one-time use and replay protection")

    east = issue("as-east")
    result = request(200, {**count, "code": east["code"], "receivedQuantity": 0},
                     task="as-east", remote=False)
    assert result["outstanding"] == 20 and read("as-east")["receiptSource"] == "COORDINATOR"
    print("PASS zero received and coordinator source")


if __name__ == "__main__":
    run()
