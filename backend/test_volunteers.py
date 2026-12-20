"""Run with uv run --with 'moto[dynamodb,ssm]' python test_volunteers.py."""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch
from moto import mock_aws
import boto3

sys.path.insert(0, str(Path(__file__).parent / "src"))


@mock_aws
def run():
    os.environ.update(AWS_DEFAULT_REGION="ap-south-1", VOLUNTEERS_TABLE="people", ASSIGNMENTS_TABLE="tasks")
    import volunteers as v
    import telegram_bot as bot

    for table in [v.people, v.tasks]:
        boto3.client("dynamodb").create_table(TableName=table.name, BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName":"id","KeyType":"HASH"}],
            AttributeDefinitions=[{"AttributeName":"id","AttributeType":"S"}])
    bot.ssm.put_parameter(Name=bot.PARAMETER, Type="SecureString",
                          Value=json.dumps({"token":"mock","secret":"test"}))
    task = "as-demo"
    v.tasks.put_item(Item={"id":task, "status":"OPEN", "version":1, "quantity":10,
        "priority":"HIGH","collectionPointName":"North","shelterName":"West"})
    def row():
        return v.tasks.get_item(Key={"id":task})["Item"]

    def send(sender, action, number, secret="test", private=True):
        user = {"id":sender}
        chat = {"id":sender,"type":"private" if private else "group"}
        update = {"update_id":number}
        if action.startswith("/"):
            update["message"] = {"chat":chat,"from":user,"text":action}
        else:
            update["callback_query"] = {"id":str(number),"message":{"chat":chat},"from":user,"data":action+":"+task}
        event = {"headers":{"X-Telegram-Bot-Api-Secret-Token":secret},
                 "requestContext":{"http":{"method":"POST"}},"body":json.dumps(update)}
        with patch.object(bot, "_telegram") as calls:
            result = bot.handler(event, None)
            if not calls.called:
                return result["statusCode"]
            assert result["statusCode"] == 200
            return calls.call_args.args[2]["text"]

    first, second = (json.loads(v.invite({},None)["body"]) for _ in range(2))
    join = "/start "+first["code"]
    assert send(1,join,1,secret="wrong")==403
    assert send(1,join,1,private=False)==200
    assert first["volunteerId"] in send(1,join,2)
    assert first["volunteerId"] not in send(2,join,3)
    assert second["volunteerId"] in send(2,"/start "+second["code"],4)
    assert "North" in send(1,"/offers",5)
    send(1,"claim",6)
    send(2,"claim",7)
    send(1,"deliver",8)
    send(2,"collect",9)
    assert row()["volunteerId"]==first["volunteerId"] and row()["version"]==2
    send(1,"collect",10)
    send(2,"deliver",11)
    assert row()["status"]=="PICKED_UP"
    send(1,"deliver",12)
    send(1,"deliver",12)
    assert row()["status"]=="DELIVERED" and row()["version"]==4 and row()["quantity"]==10
    assert "DELIVERED" in send(1,"/mine",13)
    print("PASS simulated Telegram webhook, private invitations, ownership, ordering, delivery and retry")


if __name__ == "__main__":
    run()
