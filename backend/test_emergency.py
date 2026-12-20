"""Run via uv run --with 'moto[dynamodb]' python backend/test_emergency.py."""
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
    os.environ["AWS_DEFAULT_REGION"] = "ap-south-1"
    db = boto3.client("dynamodb")
    for name in ("COLLECTION_POINTS", "SHELTER_REQUESTS", "ASSIGNMENTS"):
        os.environ[name + "_TABLE"] = name
        db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}])
    import emergency
    import assignments as store
    import seed_data

    def post(route, body=None, expected=200):
        response = emergency.handler({"httpMethod": "POST", "path": "/"+route, "body": json.dumps(body or {})}, None)
        assert response["statusCode"] == expected, response
        return json.loads(response["body"])

    def approve(plan, code, reason="Emergency call"):
        return post("emergency-approvals", {"proposal": plan, "reason": reason, "idempotencyKey": "urgent-100"}, code)

    assert seed_data.handler({}, None)["statusCode"] == 200
    points, requests, _ = emergency.snapshot()
    proposal = store.propose_allocation(points, requests)
    result = store._approve({}, {"proposal": proposal, "idempotencyKey": "ordinary-100"})
    assert result["statusCode"] == 201
    unchanged = post("emergency-preview")
    assert unchanged["releasedIds"] == []
    approve(unchanged, 400)
    north = next(row for row in emergency.snapshot()[1] if row["priority"] == "CRITICAL")
    north.update(quantity=110, version=3, status="PARTIALLY_FULFILLED")
    store.shelter_requests_table.put_item(Item=north)
    plan = post("emergency-preview")
    assert plan["ordinaryShortfall"]["CRITICAL"] == 20 and plan["summary"]["byPriority"]["CRITICAL"]["unfilled"] == 0
    assert [(row["before"], row["after"]) for row in plan["changes"]] == [(90, 110), (20, 0)]
    assert len(plan["releasedIds"]) == 1
    approve(plan, 400, "")
    approve({**plan, "changes": []}, 409)

    # Simulate a claim after the worker has validated its snapshot but before it writes.
    job_id = plan["releasedIds"][0]
    commit = store.client.transact_write_items

    def race(**args):
        job = store.assignments_table.get_item(Key={"id": job_id})["Item"]
        job.update(status="CLAIMED", volunteerId="V-123", version=job["version"]+1)
        store.assignments_table.put_item(Item=job)
        return commit(**args)

    with patch.object(store.client, "transact_write_items", side_effect=race):
        approve(plan, 409)
    assert sum(r["inventory"] for r in emergency.snapshot()[0]) == 0
    assert sum(r["allocatedQuantity"] for r in emergency.snapshot()[1]) == 230
    assert len(store._scan_all(store.assignments_table)) == 7
    approve(plan, 409)
    revised = post("emergency-preview")
    assert job_id not in revised["releasedIds"]
    result = approve(revised, 201)
    assert approve(revised, 200)["assignments"] == result["assignments"]
    approve(revised, 409, "Another reason")
    assert store.assignments_table.get_item(Key={"id": job_id})["Item"]["status"] == "CLAIMED"
    points, requests, opened = emergency.snapshot()
    assert sum(job["quantity"] for job in opened) == 210
    assert sum(r["allocatedQuantity"] for r in requests) == 230
    assert next(r for r in requests if r["priority"] == "CRITICAL")["allocatedQuantity"] == 110
    assert sum(r["inventory"] for r in points) == 0
    assert not post("emergency-preview")["releasedIds"]
    # Protect high priority peers and all non-open work when no lower tier is free.
    for job in opened:
        if job["priority"] == "HIGH":
            job["status"] = "PICKED_UP"
    critical = next(r for r in requests if r["priority"] == "CRITICAL")
    critical.update(quantity=115, status="PARTIALLY_FULFILLED")
    locked = emergency.preview(points, requests, opened)[0]
    assert not locked["releasedIds"] and locked["ordinaryShortfall"]["CRITICAL"] == 5
    high = next(job for job in opened if job["priority"] == "HIGH")
    high["status"] = "OPEN"
    # Closed and infeasible urgent needs must not cancel a useful open trip.
    critical["receivingUntil"] = "2020-01-01T00:00:00Z"
    assert not emergency.preview(points, requests, opened)[0]["releasedIds"]
    del critical["receivingUntil"]
    critical["minimumLoad"] = 10
    assert not emergency.preview(points, requests, opened)[0]["releasedIds"]
    del critical["minimumLoad"]
    fallback = emergency.preview(points, requests, opened)[0]
    assert fallback["releasedIds"] == [high["id"]]
    assert fallback["summary"]["byPriority"]["CRITICAL"]["unfilled"] == 0
    assert fallback["summary"]["byPriority"]["HIGH"]["unfilled"] == 5
    points[0]["inventory"] = 5
    assert not emergency.preview(points, requests, opened)[0]["releasedIds"]
    print("PASS priority comparison, no-op, malformed approval, claim race rollback, protected job, replay, conservation")


if __name__ == "__main__":
    run()
