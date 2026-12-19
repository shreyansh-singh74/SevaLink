"""Seed only the clearly synthetic records used by the hackathon demo."""

import json
import os
from copy import deepcopy
from decimal import Decimal

from demo_data import COLLECTION_POINTS, SHELTER_REQUESTS


def _to_dynamo(value):
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: _to_dynamo(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_dynamo(item) for item in value]
    return value


def handler(event, context):
    """Write the demo fixture to the two DynamoDB tables."""
    try:
        import boto3

        dynamodb = boto3.resource("dynamodb")
        points_table = dynamodb.Table(os.environ["COLLECTION_POINTS_TABLE"])
        requests_table = dynamodb.Table(os.environ["SHELTER_REQUESTS_TABLE"])

        with points_table.batch_writer() as batch:
            for point in deepcopy(COLLECTION_POINTS):
                batch.put_item(Item=_to_dynamo(point))

        with requests_table.batch_writer() as batch:
            for request in deepcopy(SHELTER_REQUESTS):
                batch.put_item(Item=_to_dynamo(request))

        response = {
            "message": "Simulated demo data seeded",
            "collectionPoints": len(COLLECTION_POINTS),
            "shelterRequests": len(SHELTER_REQUESTS),
            "totalInventory": sum(point["inventory"] for point in COLLECTION_POINTS),
            "totalDemand": sum(request["quantity"] for request in SHELTER_REQUESTS),
            "dataOrigin": "SIMULATED",
        }
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
            },
            "body": json.dumps(response),
        }
    except Exception as error:
        print(f"Demo seed failed: {type(error).__name__}: {error}")
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
            },
            "body": json.dumps({"error": "Could not seed simulated demo data"}),
        }

