"""Run the cloud scenario against the Lambda handlers with Moto in memory."""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import boto3
from moto import mock_aws

import test_cloud
import test_local

sys.path.insert(0, str(Path(__file__).parent / "src"))


@mock_aws
def main():
    os.environ["AWS_DEFAULT_REGION"] = "ap-south-1"
    db = boto3.client("dynamodb")
    for name in ("COLLECTION_POINTS", "SHELTER_REQUESTS", "ASSIGNMENTS"):
        os.environ[name + "_TABLE"] = name
        db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}])
    import allocation, assignments, collection_points, health, seed_data, shelter_requests

    def invoke(base, path, method="GET", payload=None, *, request_id=None):
        parts = path.strip("/").split("/")
        module = {"collection-points": collection_points, "health": health,
                  "shelter-requests": shelter_requests, "allocation-proposals": allocation
                  }.get(parts[0], assignments) if len(parts) < 3 else assignments
        response = module.handler({"httpMethod": method, "path": path,
                                   "pathParameters": {"id": parts[1]} if len(parts)>1 else {},
                                   "body": json.dumps(payload), "requestContext": {"requestId": request_id}}, None)
        return response["statusCode"], json.loads(response["body"])

    print("MOCK ONLY — in-memory DynamoDB")
    assert seed_data.handler({}, None)["statusCode"] == 200
    with patch.object(test_local, "call", invoke), patch.object(test_cloud, "call", invoke), \
            patch.object(sys, "argv", ["test_cloud.py", "mock"]):
        test_cloud.main()
    _, row = invoke("", "/shelter-requests", "POST", dict(name="Removal test", location="Gate",
        priority="HIGH", quantity=10, latitude=28.6, longitude=77.1))
    path = "/shelter-requests/" + row["id"]
    assert invoke("",path,"PUT",dict(archived=True,expectedVersion=1))[1]["status"] == "ARCHIVED"
    assert invoke("",path,"PUT",dict(archived=False,expectedVersion=1))[0] == 409
    assert invoke("",path,"PUT",dict(quantity=4,expectedVersion=2))[0] == 400
    assert invoke("",path,"PUT",dict(archived=False,expectedVersion=2))[1]["status"] == "PENDING"


if __name__ == "__main__":
    main()
