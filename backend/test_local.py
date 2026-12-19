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
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BACKEND = Path(__file__).resolve().parent


def call(base, path, method="GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=2) as response:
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
            check(status == 200 and "SIMULATED DATA" in html, "dashboard is served and labels demo data")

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

            status, point = call(base, "/collection-points", "POST", {
                "name": "Smoke test point", "location": "Test area · simulated", "inventory": 2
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
                "quantity": 3, "priority": "HIGH"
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
            status, points = call(base, "/collection-points")
            status2, requests = call(base, "/shelter-requests")
            check(status == 200 and status2 == 200 and len(points["collectionPoints"]) == 3
                  and len(requests["shelterRequests"]) == 5, "reset restores the starting scenario")
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


if __name__ == "__main__":
    main()

