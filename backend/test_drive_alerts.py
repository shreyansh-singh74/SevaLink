"""In-memory stream fan-out. Run with uv run --with 'moto[dynamodb,ssm]' python test_drive_alerts.py."""
from datetime import datetime, timedelta, timezone
import copy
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
    os.environ.update(AWS_DEFAULT_REGION="ap-south-1", VOLUNTEERS_TABLE="people",
                      ASSIGNMENTS_TABLE="tasks", DRIVES_TABLE="drives")
    import drive_alerts as alerts
    from drive_alerts import telegram_bot as bot

    table = boto3.resource("dynamodb").create_table(TableName="drives", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}])
    bot.ssm.put_parameter(Name=bot.PARAMETER, Type="SecureString", Value=json.dumps({"token":"mock"}))
    drive = dict(id="xyz", name="West", simulated=True, version=3, closed=False, trips=[],
                 broadcast=False, people=[],
                 points=[dict(id="hub", inventory=10, latitude=28.65, longitude=77.21)],
                 requests=[dict(id="gate", quantity=10, allocatedQuantity=0, confirmed=True,
                                receivingUntil=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(),
                                minimumLoad=1, priority="HIGH", latitude=28.66, longitude=77.22)])
    for i in range(1, 5):
        table.put_item(Item={"id":f"chat/{i}", "driveId":"xyz" if i != 4 else "other"})
        drive["people"].append(dict(id=f"p{i}", available=i != 3, telegram=True, telegramId=str(i), capacity=20))
    drive["people"].append(dict(id="manual", available=True))

    def stream(old, new, latest=None):
        table.put_item(Item={"id":"xyz", "data":json.dumps(latest or new)})
        event = {"Records":[{"eventName":"MODIFY", "dynamodb":{"SequenceNumber":"77",
                 "OldImage":{"data":{"S":json.dumps(old)}}, "NewImage":{"data":{"S":json.dumps(new)}}}}]}
        return alerts.handler(event, None)["batchItemFailures"]

    with patch.object(bot, "_telegram") as send:
        published = copy.deepcopy(drive)
        published.update(version=4, broadcast=True)
        # New members get a welcome message from the webhook.
        published["people"].append(dict(id="p5", available=True, telegram=True, telegramId="5", capacity=20))
        assert not stream(drive, published, dict(published, closed=True))
        assert not stream(drive, published, dict(published, version=5, requests=[]))
        assert not send.called
        send.side_effect = [None, RuntimeError(), None]
        assert stream(drive, published) == [{"itemIdentifier":"77"}]
        assert not stream(drive, published)
        assert not stream(drive, published)
        assert [c.args[2]["chat_id"] for c in send.call_args_list] == [1,2,2]
        assert send.call_args.args[2]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "br:offers"
        reduced = copy.deepcopy(published)
        reduced["version"] += 1
        reduced["points"][0]["inventory"] = 5
        assert not stream(published, reduced)
        assert send.call_count == 3
        send.side_effect = None
        assigned = dict(reduced, version=6, broadcast=False, trips=[dict(id="abc", personId="p1",status="ASSIGNED",quantity=5)])
        assert not stream(reduced, assigned)
        assert send.call_count == 4 and send.call_args.args[2]["chat_id"] == 1
        assert send.call_args.args[2]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "br:mine"
        assert not alerts.handler({"Records":[{"eventName":"MODIFY","dynamodb":{"NewImage":{}}}]},None)["batchItemFailures"]
        assert send.call_count == 4
    print("PASS stream publish, verification, stale/closed, retries, checkpoint, partial claim, direct assignment")


if __name__ == "__main__":
    run()
