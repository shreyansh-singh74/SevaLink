"""Exercise the real bot service and DynamoDB transactions with Moto, no network."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import os
import json
import sys

import boto3
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).parent / "src"))


@mock_aws
def run():
    os.environ.update(AWS_DEFAULT_REGION="ap-south-1", VOLUNTEERS_TABLE="people",
                      ASSIGNMENTS_TABLE="tasks", COLLECTION_POINTS_TABLE="points", SHELTER_REQUESTS_TABLE="requests")
    import volunteers as v
    import telegram_bot as bot

    for name in ("people", "tasks", "points", "requests"):
        boto3.client("dynamodb").create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName":"id","KeyType":"HASH"}],
            AttributeDefinitions=[{"AttributeName":"id","AttributeType":"S"}])
    for name in ("points", "requests"):
        v.db.Table(name).put_item(Item={"id":name, "latitude":Decimal("28.6"), "longitude":Decimal("77.1")})
    for n in range(1, 11):
        v.people.put_item(Item={"id":f"telegram#{n}", "volunteerId":f"V-{n}"})
    original = {"id":"as-large", "quantity":80, "status":"OPEN", "version":1, "minimumLoad":10,
                "collectionPointName":"Depot", "collectionPointId":"points", "shelterName":"East",
                "shelterRequestId":"requests", "priority":"HIGH"}

    def get(key):
        return v.tasks.get_item(Key={"id":key})["Item"]

    def act(sender, action, event):
        result, buttons = v.process(str(sender), action, str(event))
        for _, button in buttons:
            assert bot.BUTTON.fullmatch(button) and len(button.encode()) <= 64, button
        return result, dict(buttons)

    v.tasks.put_item(Item=original)
    text, buttons = act(1, "/start as-large", 1)
    assert text.count("https://www.google.com/maps") == 2
    assert bot.CARRY.fullmatch("/carry as-large:1 20")
    action = buttons["Claim 20 · 60 left"]
    for i, amount in enumerate([0, 9, 71, 81]):
        act(1, f"take:as-large:1:{amount}", 10+i)
    assert get("as-large")["quantity"] == 80
    text, actions = act(1, action, 20)
    assert "Claimed 20" in text and get("as-large")["quantity"] == 60
    child = actions["Collected"].split(":")[1]
    assert get(child)["parentAssignmentId"] == "as-large"
    assert "Already recorded" in act(1, action, 20)[0]
    for sender in range(2, 11):
        assert v.STALE in act(sender, action, 20+sender)[0]
    assert get("as-large")["quantity"] == 60
    assert v.STALE in act(2, actions["I cannot make it"], 31)[0]
    act(1, actions["I cannot make it"], 32)
    assert get(child)["status"] == "OPEN" and "volunteerId" not in get(child)
    assert v.STALE in act(1, actions["Collected"], 33)[0]
    _, actions = act(2, f"take:{child}:2:20", 34)
    _, transit = act(2, actions["Collected"], 35)
    assert v.STALE in act(2, actions["I cannot make it"], 36)[0]
    _, flagged = act(2, transit["Report problem"], 37)
    assert get(child)["problem"] and get(child)["status"] == "PICKED_UP"
    act(2, flagged["Delivered"], 38)
    assert get(child)["status"] == "DELIVERED"
    for i in range(2,5):
        act(i+1, f"take:as-large:{i}:20", 40+i)
    rows = v.tasks.scan()["Items"]
    assert len(rows) == 4 and sum(row["quantity"] for row in rows) == 80
    print("PASS pins, minimums, partial claims, stale buttons, duplicate updates, release, help and conservation")

    cutoff = datetime.now(timezone.utc) + timedelta(minutes=25)
    v.tasks.put_item(Item=dict(original, id="as-time", receivingUntil=cutoff.isoformat()))
    _, eta = act(1, "take:as-time:1:20", 52)
    assert "too late" in act(1, eta["In 30 min"], 53)[0]
    assert get("as-time")["quantity"] == 80
    _, claimed = act(1, eta["In 20 min"], 54)
    assert get(claimed["Collected"].split(":")[1])["expectedArrival"]
    for n in range(8):
        v.tasks.put_item(Item=dict(original, id=f"as-{n}"))
    _, pages = act(1, "/offers", 55)
    _, pages = act(1, pages["Next"], 56)
    assert "Previous" in pages
    print("PASS receiving window, ETA capture and pagination")

    import assignments

    def reopen(key, body):
        return assignments.handler({
            "httpMethod": "POST", "path": f"/assignments/{key}/reopen",
            "pathParameters": {"id": key}, "body": json.dumps(body),
        }, None)["statusCode"]

    legacy = dict(original, id="as-old", status="CLAIMED", volunteerName="Ravi",
                  version=2, claimedAt="2026-12-01T00:00:00Z")
    for changes in ({"volunteerId": "V-3"}, {"status": "PICKED_UP"}, {"status": "DELIVERED"}):
        v.tasks.put_item(Item={**legacy, **changes})
        assert reopen("as-old", {"expectedVersion": 2}) == 409
    v.tasks.put_item(Item=legacy)
    for body in ({}, {"expectedVersion": True}, {"expectedVersion": "2"}):
        assert reopen("as-old", body) == 400
    assert reopen("as-old", {"expectedVersion": 1}) == 409
    assert reopen("as-old", {"expectedVersion": 2}) == 200
    assert reopen("as-old", {"expectedVersion": 2}) == 409
    row = get("as-old")
    assert row["status"] == "OPEN" and row["version"] == 3 and row["quantity"] == 80
    assert "volunteerName" not in row and "claimedAt" not in row
    act(3, "take:as-old:3:80", 57)
    assert get("as-old")["volunteerId"] == "V-3"
    print("PASS legacy name-only reopen, version checks and verified reclaim")


if __name__ == "__main__":
    run()
