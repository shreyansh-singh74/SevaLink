"""Small AWS endpoint used to verify the deployed API Gateway and Lambda path."""

import json


def handler(event, context):
    """Return a minimal health response without reading or changing project data."""
    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps({
            "ok": True,
            "mode": "aws",
            "dataOrigin": "SIMULATED",
        }),
    }
