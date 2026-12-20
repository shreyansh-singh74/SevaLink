"""Exercise a freshly seeded AWS demo. This reserves stock and leaves the revised plan in place."""

import argparse

from src.demo_data import COLLECTION_POINTS, SHELTER_REQUESTS
from test_local import call, check, check_dispatch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="Deployed API Gateway base URL including stage")
    base = parser.parse_args().base.rstrip("/")
    status, health = call(base, "/health")
    check(status == 200 and health.get("mode") == "aws" and health.get("dataOrigin") == "SIMULATED",
          "simulated AWS endpoint")
    for path, key, fixture in [
        ("/collection-points", "collectionPoints", COLLECTION_POINTS),
        ("/shelter-requests", "shelterRequests", SHELTER_REQUESTS),
        ("/assignments", "assignments", []),
    ]:
        status, response = call(base, path)
        check(status == 200 and sorted(response[key], key=lambda row: row["id"])
              == sorted(fixture, key=lambda row: row["id"]), f"fresh fixture at {path}")

    status, proposal = call(base, "/allocation-proposals", "POST", {})
    check(status == 200 and proposal["inputs"] == {
        "usableStock": 230, "requested": 240, "allocated": 230, "unfilled": 10,
    }, "230 allocated against demand of 240")
    payload = {"proposal": proposal, "idempotencyKey": "approval-run-0001"}
    status, approved = call(base, "/allocation-approvals", "POST", payload)
    if status != 201:
        raise AssertionError(f"Approval failed ({status}): {approved}")
    check(len(approved["assignments"]) == 6, "six pickups approved")
    status, replay = call(base, "/allocation-approvals", "POST", payload)
    check(status == 200 and replay.get("idempotentReplay")
          and replay["assignments"] == approved["assignments"], "approval replay returns original pickups")
    status, _ = call(base, "/allocation-approvals", "POST",
                     {**payload, "idempotencyKey": "approval-stale-demo"})
    check(status == 409, "old proposal rejected with a fresh approval key")
    if base == "mock":
        check_dispatch(base, approved["assignments"])
    else:
        print("Use linked Telegram accounts for the AWS volunteer walkthrough.")


if __name__ == "__main__":
    main()
