"""Exercise a split during coordinator review through the final shelter count."""
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
import boto3
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).parent / "src"))


@mock_aws
def run():
    os.environ.update(AWS_DEFAULT_REGION="ap-south-1", VERIFIED_CLAIMS_ONLY="true")
    db = boto3.client("dynamodb")
    for name in ("COLLECTION_POINTS", "SHELTER_REQUESTS", "ASSIGNMENTS", "VOLUNTEERS"):
        os.environ[name + "_TABLE"] = name
        db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                        KeySchema=[{"AttributeName":"id","KeyType":"HASH"}],
                        AttributeDefinitions=[{"AttributeName":"id","AttributeType":"S"}])
    import assignments as store
    import seed_data
    import emergency
    import volunteers
    import receipts
    seed_data.handler({}, None)
    points, needs, _ = emergency.snapshot()
    proposal = store.propose_allocation(points, needs)
    result = store._approve({}, {"proposal":proposal, "idempotencyKey":"handoff-001"})
    assert result["statusCode"] == 201
    _, needs, jobs = emergency.snapshot()
    offer = next(j for j in jobs if j["quantity"] == 80)
    request = next(r for r in needs if r["id"] == offer["shelterRequestId"])
    event = {"pathParameters":{"id":request["id"]}, "path":"/shelter-requests/x/replan","httpMethod":"POST"}

    def edit(expected, **changes):
        versions = {j["id"]:int(j["version"]) for j in jobs if j["shelterRequestId"] == request["id"]}
        body = dict(expectedVersion=int(request["version"]), openVersions=versions, **changes)
        response = store.handler(dict(event,body=json.dumps(body)),None)
        assert response["statusCode"] == expected, response

    now = datetime.now(timezone.utc)
    edit(400, updateWindow=True, receivingUntil=(now-timedelta(hours=1)).isoformat())
    edit(400, updateWindow=True, minimumLoad=30)
    edit(200, updateWindow=True, minimumLoad=10, receivingUntil=(now+timedelta(hours=2)).isoformat(),
         confirmedBy="Desk", confirmedAt=now.isoformat())
    _, needs, jobs = emergency.snapshot()
    request = next(r for r in needs if r["id"] == offer["shelterRequestId"])
    offer = next(j for j in jobs if j["quantity"] == 80)
    code = json.loads(volunteers.invite({}, None)["body"])["code"]
    volunteers.process("99", "/start "+code, "1")
    _, buttons = volunteers.process("99", f'take:{offer["id"]}:{offer["version"]}:20', "2")
    _, actions = volunteers.process("99",dict(buttons)["In 20 min"],"3")
    opened = [j["id"] for j in jobs if j["shelterRequestId"] == request["id"]]
    edit(409,quantity=80,openAssignmentIds=opened)
    _, _, jobs = emergency.snapshot()
    edit(200,quantity=80,openAssignmentIds=opened)
    action = dict(actions)["Collected"]
    child = action.split(":")[1]
    _, actions = volunteers.process("99",action,"4")
    volunteers.process("99",dict(actions)["Delivered"],"5")
    issue = receipts.handler({"pathParameters":{"id":child},"path":"/receipt-code"},None)
    body = dict(id=child,code=json.loads(issue["body"])["code"],expectedVersion=3,receivedQuantity=17)
    reply = receipts.handler({"requestContext":{"http":{"method":"POST"}},"body":json.dumps(body)},None)
    assert json.loads(reply["body"])["outstanding"] == 3
    points, needs, _ = emergency.snapshot()
    assert sum(p["inventory"] for p in points) == 70
    assert sum(r.get("allocatedQuantity",0) for r in needs) == 160
    print("PASS window update, stale split, protected 20, released 70, collected, delivered, 17 received, 3 disputed")


if __name__ == "__main__":
    run()
