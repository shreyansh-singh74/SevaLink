#!/usr/bin/env python3
"""Smoke-check the local API and UI using only the Python standard library."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BACKEND = Path(__file__).resolve().parent


def call(base, path, method="GET", payload=None, *, request_id=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if request_id:
        headers["X-Request-Id"] = request_id
    request = Request(
        base + path,
        data=data,
        method=method,
        headers=headers,
    )
    try:
        with urlopen(request, timeout=15) as response:
            raw = response.read()
            if not raw:
                payload = {}
            elif response.headers.get_content_type() == "application/json":
                payload = json.loads(raw)
            else:
                payload = raw.decode("utf-8")
            return response.status, payload
    except HTTPError as error:
        raw = error.read()
        return error.code, json.loads(raw) if raw else {}
    except URLError as error:
        raise RuntimeError(f"Could not reach local API: {error}") from error


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f"PASS  {message}")


def race_claims(base, pickup_id):
    start = Barrier(10, timeout=5)

    def claim(index):
        start.wait()
        return call(base, f"/assignments/{pickup_id}/claim", "POST",
                    {"volunteerName": f"Demo volunteer {index}"}, request_id=f"{pickup_id}-{index}")

    with ThreadPoolExecutor(max_workers=10) as pool:
        return list(pool.map(claim, range(10)))


def check_dispatch(base, assignments):
    north = "sh-north-critical-demo"
    west = "sh-west-medium-demo"
    pickups = {row["quantity"]: row["id"] for row in assignments if row["shelterRequestId"] == north}
    check(set(pickups) == {80, 10}, "North A has separate 80- and 10-blanket pickups")
    path = f"/shelter-requests/{north}"
    _, original = call(base, path)
    review = {"quantity": 80, "expectedVersion": original["version"],
              "openAssignmentIds": list(pickups.values())}

    # All clients start after the coordinator has opened the change review.
    results = race_claims(base, pickups[80])
    winners = [row for status, row in results if status == 200]
    check(len(winners) == 1 and winners[0]["status"] == "CLAIMED"
          and sum(status == 409 for status, _ in results) == 9,
          "10 concurrent claims produce one winner and nine conflicts")

    def read_pickups():
        return {row["id"]: row for row in call(base, "/assignments")[1]["assignments"]}

    def inventory():
        return sum(row["inventory"] for row in call(base, "/collection-points")[1]["collectionPoints"])

    before = read_pickups()
    check(before[pickups[80]] == winners[0], "the winning volunteer owns the persisted pickup")
    status, _ = call(base, path + "/replan", "POST", review)
    check(status == 409 and call(base, path)[1] == original and read_pickups() == before
          and inventory() == 0, "a claim during review invalidates the entire change")

    review["openAssignmentIds"] = [pickups[10]]
    status, _ = call(base, path + "/replan", "POST", {**review, "quantity": 79})
    check(status == 409 and call(base, path)[1] == original and read_pickups() == before
          and inventory() == 0, "reducing below the claimed 80 requires manual review")

    status, result = call(base, path + "/replan", "POST", review)
    check(status == 200 and result["protectedQuantity"] == 80 and result["releasedQuantity"] == 10
          and result["request"]["allocatedQuantity"] == result["request"]["quantity"] == 80
          and call(base, path)[1] == result["request"], "reducing 90 to 80 releases only 10 blankets")
    after = read_pickups()
    check(after[pickups[10]]["status"] == "CANCELLED"
          and all(after[key] == row for key, row in before.items() if key != pickups[10]),
          "only the open North A pickup changes")
    status, _ = call(base, path + "/replan", "POST", review)
    check(status == 409 and inventory() == 10 and read_pickups() == after,
          "replaying the change cannot credit stock twice")
    status, _ = call(base, f"/assignments/{pickups[10]}/claim", "POST", {"volunteerName": "Late"})
    check(status == 409, "cancelled pickups cannot be claimed")

    status, proposal = call(base, "/allocation-proposals", "POST", {})
    check(status == 200 and [(row["shelterRequestId"], row["quantity"])
                             for row in proposal["assignments"]] == [(west, 10)]
          and inventory() == 10, "the revised preview proposes 10 for West without reserving them")
    status, _ = call(base, "/allocation-approvals", "POST", {
        "proposal": proposal, "idempotencyKey": "approval-run-0002",
    })
    final = read_pickups()
    west_request = call(base, f"/shelter-requests/{west}")[1]
    check(status == 201 and west_request["allocatedQuantity"] == west_request["quantity"] == 30
          and final[pickups[80]] == winners[0] and inventory() == 0
          and sum(row["quantity"] for row in final.values() if row["status"] != "CANCELLED") == 230,
          "separate approval fills West, preserves the claimed 80 and accounts for all 230")


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    with tempfile.TemporaryDirectory(prefix="blanket-run-smoke-") as temp_dir:
        env = os.environ.copy()
        env["BLANKET_RUN_DATA_FILE"] = str(Path(temp_dir) / "store.json")
        process = subprocess.Popen(
            [sys.executable, str(BACKEND / "local_server.py"), "--port", str(port)],
            cwd=BACKEND,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(40):
                if process.poll() is not None:
                    raise RuntimeError("Local server exited before becoming ready")
                try:
                    status, health = call(base, "/health")
                    if status == 200:
                        break
                except (RuntimeError, TimeoutError):
                    time.sleep(0.1)
            else:
                raise RuntimeError("Local server did not become ready")

            status, html = call(base, "/")
            check(status == 200 and 'id="root"' in html and "/assets/" in html,
                  "compiled React dashboard shell is served")

            status, health = call(base, "/health")
            check(status == 200 and health["mode"] == "local", "health endpoint reports local mode")

            status, points = call(base, "/collection-points")
            check(status == 200 and len(points["collectionPoints"]) == 3, "seed starts with three collection points")
            check(sum(item["inventory"] for item in points["collectionPoints"]) == 230, "seed inventory totals 230 blankets")

            status, requests = call(base, "/shelter-requests")
            check(status == 200 and len(requests["shelterRequests"]) == 5, "seed starts with five shelter requests")
            check(sum(item["quantity"] for item in requests["shelterRequests"]) == 240, "seed demand totals 240 blankets")

            status, invalid = call(base, "/shelter-requests", "POST", {
                "name": "Invalid request", "location": "Demo", "quantity": 0
            })
            check(status == 400 and "error" in invalid, "invalid quantities are rejected")

            status, no_coords = call(base, "/collection-points", "POST", {
                "name": "Unmapped point", "location": "Demo", "inventory": 2
            })
            check(status == 400 and "latitude" in no_coords["error"],
                  "new collection points must include approximate coordinates")

            status, point = call(base, "/collection-points", "POST", {
                "name": "Smoke test point", "location": "Test area · simulated", "inventory": 2,
                "latitude": 28.6139, "longitude": 77.2090,
            })
            check(status == 201 and point["inventory"] == 2, "a collection point can be added")
            status, changed_point = call(base, f"/collection-points/{point['id']}", "PUT", {"inventory": 5})
            check(status == 200 and changed_point["inventory"] == 5 and changed_point["version"] == 2,
                  "collection stock can be updated and versioned")
            status, point_readback = call(base, f"/collection-points/{point['id']}")
            check(status == 200 and point_readback["inventory"] == 5,
                  "collection stock update is visible on the next read")

            status, request = call(base, "/shelter-requests", "POST", {
                "name": "Smoke test request", "location": "Test area · simulated",
                "quantity": 3, "priority": "HIGH", "latitude": 28.6139, "longitude": 77.2090,
            })
            check(status == 201 and request["priority"] == "HIGH", "a shelter request can be added")
            status, changed_request = call(
                base, f"/shelter-requests/{request['id']}", "PUT", {"quantity": 7}
            )
            check(status == 200 and changed_request["quantity"] == 7 and changed_request["version"] == 2,
                  "a shelter request can be updated and versioned")
            status, request_readback = call(base, f"/shelter-requests/{request['id']}")
            check(status == 200 and request_readback["quantity"] == 7,
                  "request update is visible on the next read")

            status, reset = call(base, "/seed-data", "POST", {})
            check(status == 200 and reset["dataOrigin"] == "SIMULATED", "demo records can be reset")

            status, stale_proposal = call(base, "/allocation-proposals", "POST", {})
            check(status == 200 and stale_proposal["inputs"]["usableStock"] == 230
                  and stale_proposal["inputs"]["requested"] == 240,
                  "allocation proposal reads the current demo stock and requests")
            request_id = stale_proposal["assignments"][0]["shelterRequestId"]
            status, current_request = call(base, f"/shelter-requests/{request_id}")
            status, changed_request = call(
                base, f"/shelter-requests/{request_id}", "PUT",
                {"quantity": current_request["quantity"] + 1},
            )
            check(status == 200, "request changes update the input version")
            status, stale_result = call(base, "/allocation-approvals", "POST", {
                "proposal": stale_proposal, "idempotencyKey": "stale-plan-0001",
            })
            check(status == 409 and "fresh plan" in stale_result["error"].lower(),
                  "approval rejects a proposal after its inputs change")

            status, reset = call(base, "/seed-data", "POST", {})
            check(status == 200, "demo can reset after the stale-plan scenario")
            status, proposal = call(base, "/allocation-proposals", "POST", {})
            check(status == 200 and proposal["inputs"] == {
                "usableStock": 230, "requested": 240, "allocated": 230, "unfilled": 10,
            }, "allocation prioritizes requests and reports the real shortfall")
            check(proposal["summary"]["byPriority"]["CRITICAL"]["unfilled"] == 0
                  and proposal["summary"]["byPriority"]["HIGH"]["unfilled"] == 0
                  and sum(row["quantity"] for row in proposal["assignments"]) == 230,
                  "critical and high tiers are filled before lower-priority demand")

            status, approved = call(base, "/allocation-approvals", "POST", {
                "proposal": proposal, "idempotencyKey": "approval-run-0001",
            })
            check(status == 201 and len(approved["assignments"]) == len(proposal["assignments"]),
                  "approval reserves the proposed stock and opens pickup tasks")
            assignment_ids = [row["id"] for row in approved["assignments"]]

            status, retry = call(base, "/allocation-approvals", "POST", {
                "proposal": proposal, "idempotencyKey": "approval-run-0001",
            })
            check(status == 200 and [row["id"] for row in retry["assignments"]] == assignment_ids,
                  "approval retries return the same assignments without reserving twice")

            status, points_after = call(base, "/collection-points")
            status2, requests_after = call(base, "/shelter-requests")
            check(status == 200 and status2 == 200
                  and sum(row["inventory"] for row in points_after["collectionPoints"]) == 0
                  and sum(row.get("allocatedQuantity", 0) for row in requests_after["shelterRequests"]) == 230,
                  "approval updates usable stock and tracks committed shelter quantities")

            status, next_proposal = call(base, "/allocation-proposals", "POST", {})
            check(status == 200 and next_proposal["inputs"]["requested"] == 10
                  and next_proposal["inputs"]["allocated"] == 0
                  and next_proposal["assignments"] == [],
                  "a new proposal uses only remaining demand and cannot reallocate committed stock")

            status, assignments = call(base, "/assignments")
            check(status == 200 and len(assignments["assignments"]) == len(assignment_ids)
                  and all(row["status"] == "OPEN" for row in assignments["assignments"]),
                  "pickup assignments persist and can be reloaded")
            check_dispatch(base, assignments["assignments"])

            call(base, "/seed-data", "POST", {})
            status, points = call(base, "/collection-points")
            status2, requests = call(base, "/shelter-requests")
            check(status == 200 and status2 == 200
                  and sum(row["inventory"] for row in points["collectionPoints"]) == 230
                  and sum(row["quantity"] for row in requests["shelterRequests"]) == 240
                  and not call(base, "/assignments")[1]["assignments"], "reset restores the starting scenario")
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


if __name__ == "__main__":
    main()

