"""Small AWS endpoint used to verify the deployed API Gateway and Lambda path."""

import json
import os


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
            "receiptBase": os.getenv("RECEIPT_BASE"),
            "dataOrigin": "SIMULATED",
        }),
    }
