#!/usr/bin/env python3
"""Dependency-free local API and static UI for the Blanket Run prototype.

The route names and JSON responses match the API Gateway routes in template.yaml.
Local records are persisted under backend/.local/ and are all demo data.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import mimetypes
import os
import re
import sys
import threading
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
WEB = ROOT / "frontend"
sys.path.insert(0, str(SRC))

from demo_data import COLLECTION_POINTS, SHELTER_REQUESTS  # noqa: E402
from allocation_engine import propose_allocation  # noqa: E402
from shelter_requests import archive_status
from request_change import ChangeConflict, prepare_change  # noqa: E402

DATA_FILE = Path(os.environ.get("BLANKET_RUN_DATA_FILE", ROOT / ".local" / "store.json")).resolve()
DATA_DIR = DATA_FILE.parent
PRIORITIES = {"CRITICAL", "HIGH", "MEDIUM"}
LOCK = threading.RLock()


def _json_default(value):
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"Cannot encode {type(value).__name__}")


def _initial_data():
    return {
        "collectionPoints": copy.deepcopy(COLLECTION_POINTS),
        "shelterRequests": copy.deepcopy(SHELTER_REQUESTS),
        "assignments": [],
        "approvalKeys": {},
    }


def _read_data():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        data = _initial_data()
        _write_data(data)
        return data
    with DATA_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)
    data.setdefault("assignments", [])
    data.setdefault("approvalKeys", {})
    return data


def _write_data(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp = DATA_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temp, DATA_FILE)


def _valid_text(body, field):
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"'{field}' must be a non-empty string")
    return value.strip()


def _valid_count(body, field, allow_zero=False):
    value = body.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"'{field}' must be an integer")
    minimum = 0 if allow_zero else 1
    if value < minimum:
        raise ValueError(f"'{field}' must be at least {minimum}")
    return value


def _valid_coordinate(body, field, minimum, maximum):
    value = body.get(field)
    if isinstance(value, bool):
        raise ValueError(f"'{field}' must be a valid approximate coordinate")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"'{field}' must be a valid approximate coordinate") from error
    if not math.isfinite(number) or number < minimum or number > maximum:
        raise ValueError(f"'{field}' must be between {minimum} and {maximum}")
    return number


def _find_one(items, record_id):
    return next((item for item in items if item["id"] == record_id), None)


class BlanketRunHandler(BaseHTTPRequestHandler):
    server_version = "BlanketRunLocal/1.0"

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _send(self, status, payload, content_type="application/json; charset=utf-8"):
        if isinstance(payload, (dict, list)):
            raw = json.dumps(payload, default=_json_default).encode("utf-8")
        else:
            raw = payload if isinstance(payload, bytes) else str(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 32_000:
                raise ValueError("Request body is too large")
            raw = self.rfile.read(length) if length else b"{}"
            value = json.loads(raw.decode("utf-8"))
            if not isinstance(value, dict):
                raise ValueError("Request body must be a JSON object")
            return value
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Request body must be valid JSON") from error

    def _send_frontend_file(self, path):
        frontend_build = (WEB / "dist").resolve()
        if not frontend_build.is_dir():
            return self._send(
                503,
                "React frontend is not built yet. In backend/frontend run `npm install` and `npm run build`.",
                "text/plain; charset=utf-8",
            )
        requested = "index.html" if path == "/" else path.lstrip("/")
        candidate = (frontend_build / requested).resolve()
        if not candidate.is_relative_to(frontend_build) or not candidate.is_file():
            return self._send(404, {"error": "Frontend file not found"})
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
            content_type += "; charset=utf-8"
        return self._send(200, candidate.read_bytes(), content_type)

    def _route(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = re.fullmatch(r"/(collection-points|shelter-requests)(?:/([^/]+))?", path)
        if match:
            kind, record_id = match.groups()
            key = "collectionPoints" if kind == "collection-points" else "shelterRequests"
            return key, record_id
        return None, None

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/":
            return self._send_frontend_file(path)
        if path == "/trip":
            return self._send_frontend_file_trip()
        if path == "/health":
            return self._send(200, {"ok": True, "mode": "local", "dataOrigin": "SIMULATED"})
        if path == "/assignments":
            with LOCK:
                data = _read_data()
                return self._send(200, {"assignments": data["assignments"]})

        key, record_id = self._route()
        if not key:
            if path != "/" and not path.startswith("/health"):
                return self._send_frontend_file(path)
            return self._send(404, {"error": "Route not found"})
        with LOCK:
            data = _read_data()
            if record_id is None:
                field = "collectionPoints" if key == "collectionPoints" else "shelterRequests"
                return self._send(200, {field: data[key]})
            item = _find_one(data[key], record_id)
            if item is None:
                return self._send(404, {"error": "Record not found"})
            return self._send(200, item)

    def _send_frontend_file_trip(self):
        return self._send(200, (SRC / "trip.html").read_text(), "text/html; charset=utf-8")

    def _drive(self, remote):
        from drives import execute
        folder = DATA_DIR / "drives"
        def load(key):
            path = folder / (key + ".json")
            return json.loads(path.read_text()) if path.exists() else None
        def save(state):
            state["version"] += 1
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = folder / (state["id"] + ".json")
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state))
            tmp.replace(path)
        try:
            if self.headers.get_content_type() != "application/json":
                return self._send(400, {"error":"Use JSON."})
            body = self._body()
            with LOCK:
                result = execute(body, remote, load, save, "/trip")
            return self._send(result["statusCode"], result["body"])
        except ValueError:
            return self._send(400, {"error":"Check the request."})

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path in ("/drives", "/trip"):
            return self._drive(path == "/trip")
        replan = re.fullmatch(r"/shelter-requests/([^/]+)/replan", path)
        if replan:
            try:
                body = self._body()
                with LOCK:
                    data = _read_data()
                    request = _find_one(data["shelterRequests"], replan.group(1))
                    if request is None:
                        return self._send(404, {"error": "Request not found"})
                    updated, released = prepare_change(request, data["assignments"], body)
                    released_ids = {row["id"] for row in released}
                    credits = {}
                    for row in data["assignments"]:
                        if row["id"] in released_ids:
                            row["status"] = "CANCELLED"
                            row["version"] += 1
                            source = row["collectionPointId"]
                            credits[source] = credits.get(source, 0) + row["quantity"]
                    for source, quantity in credits.items():
                        point = _find_one(data["collectionPoints"], source)
                        if point is None:
                            raise ChangeConflict("Collection point missing. Review the plan.")
                        field = "usableInventory" if "usableInventory" in point else "inventory"
                        point[field] += quantity
                        point["version"] += 1
                    request.update(updated)
                    _write_data(data)
                return self._send(200, {
                    "request": updated, "releasedQuantity": sum(credits.values()),
                    "protectedQuantity": updated["allocatedQuantity"],
                })
            except ChangeConflict as error:
                return self._send(409, {"error": str(error)})
            except (ValueError, TypeError, KeyError) as error:
                return self._send(400, {"error": str(error)})
        if path == "/allocation-proposals":
            try:
                with LOCK:
                    data = _read_data()
                    proposal = propose_allocation(
                        data["collectionPoints"], data["shelterRequests"]
                    )
                return self._send(200, proposal)
            except (KeyError, TypeError, ValueError) as error:
                return self._send(400, {"error": str(error)})
            except Exception as error:
                print(f"Allocation proposal failed: {type(error).__name__}: {error}")
                return self._send(500, {"error": "Could not generate an allocation proposal"})
        if path == "/allocation-approvals":
            try:
                body = self._body()
                idempotency_key = _valid_text(body, "idempotencyKey")
                if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", idempotency_key):
                    raise ValueError("'idempotencyKey' must be 8–80 letters, numbers, '_' or '-'")
                submitted = body.get("proposal")
                if not isinstance(submitted, dict):
                    raise ValueError("'proposal' must be an allocation proposal")
                with LOCK:
                    data = _read_data()
                    prior = data["approvalKeys"].get(idempotency_key)
                    if prior is not None:
                        replay = copy.deepcopy(prior)
                        replay["idempotentReplay"] = True
                        return self._send(200, replay)

                    canonical = propose_allocation(
                        data["collectionPoints"], data["shelterRequests"]
                    )
                    if not canonical["assignments"]:
                        return self._send(409, {"error": "No usable stock can be allocated to open requests."})
                    if submitted.get("inputVersions") != canonical.get("inputVersions"):
                        return self._send(409, {
                            "error": "Stock or shelter requests changed. Generate a fresh plan before approving."
                        })
                    proposed_rows = submitted.get("assignments")
                    if not isinstance(proposed_rows, list):
                        raise ValueError("Proposal assignments must be a list")
                    if any(
                        not isinstance(row, dict)
                        or not isinstance(row.get("collectionPointId"), str)
                        or not isinstance(row.get("shelterRequestId"), str)
                        or isinstance(row.get("quantity"), bool)
                        or not isinstance(row.get("quantity"), int)
                        or row["quantity"] < 1
                        for row in proposed_rows
                    ):
                        raise ValueError("Proposal assignment rows are invalid")
                    submitted_pairs = sorted(
                        (row.get("collectionPointId"), row.get("shelterRequestId"), row.get("quantity"))
                        for row in proposed_rows if isinstance(row, dict)
                    )
                    current_pairs = sorted(
                        (row["collectionPointId"], row["shelterRequestId"], row["quantity"])
                        for row in canonical["assignments"]
                    )
                    if submitted_pairs != current_pairs or len(submitted_pairs) != len(proposed_rows):
                        return self._send(409, {
                            "error": "This proposal no longer matches the current allocation. Generate a fresh plan."
                        })

                    points_by_id = {point["id"]: point for point in data["collectionPoints"]}
                    requests_by_id = {request["id"]: request for request in data["shelterRequests"]}
                    point_totals = {}
                    request_totals = {}
                    for row in canonical["assignments"]:
                        point_totals[row["collectionPointId"]] = (
                            point_totals.get(row["collectionPointId"], 0) + row["quantity"]
                        )
                        request_totals[row["shelterRequestId"]] = (
                            request_totals.get(row["shelterRequestId"], 0) + row["quantity"]
                        )

                    for point_id, quantity in point_totals.items():
                        point = points_by_id[point_id]
                        stock_field = "usableInventory" if "usableInventory" in point else "inventory"
                        if int(point.get(stock_field, 0)) < quantity:
                            return self._send(409, {"error": "Usable stock changed. Generate a fresh plan."})
                        point[stock_field] = int(point.get(stock_field, 0)) - quantity
                        point["version"] = int(point.get("version", 1)) + 1

                    for request_id, quantity in request_totals.items():
                        request = requests_by_id[request_id]
                        allocated = int(request.get("allocatedQuantity", 0)) + quantity
                        if allocated > int(request["quantity"]):
                            return self._send(409, {"error": "Shelter demand changed. Generate a fresh plan."})
                        request["allocatedQuantity"] = allocated
                        request["status"] = (
                            "FULFILLED" if allocated == int(request["quantity"]) else "PARTIALLY_FULFILLED"
                        )
                        request["version"] = int(request.get("version", 1)) + 1

                    now = datetime.now(timezone.utc).isoformat()
                    approved_assignments = []
                    for row in canonical["assignments"]:
                        assignment = {
                            **row,
                            "id": f"as-{uuid.uuid4().hex[:12]}",
                            "status": "OPEN",
                            "createdAt": now,
                            "dataOrigin": "SIMULATED",
                            "version": 1,
                        }
                        approved_assignments.append(assignment)
                    data["assignments"].extend(approved_assignments)
                    result = {
                        "message": "Allocation approved; stock is reserved and pickup tasks are open.",
                        "approvalId": f"approval-{uuid.uuid4().hex[:12]}",
                        "assignments": approved_assignments,
                        "count": len(approved_assignments),
                        "dataOrigin": "SIMULATED",
                        "idempotentReplay": False,
                    }
                    data["approvalKeys"][idempotency_key] = copy.deepcopy(result)
                    _write_data(data)
                return self._send(201, result)
            except (KeyError, TypeError, ValueError) as error:
                return self._send(400, {"error": str(error)})
            except Exception as error:
                print(f"Allocation approval failed: {type(error).__name__}: {error}")
                return self._send(500, {"error": "Could not approve this allocation"})
        claim_match = re.fullmatch(r"/assignments/([^/]+)/claim", path)
        if claim_match:
            try:
                assignment_id = claim_match.group(1)
                volunteer_name = _valid_text(self._body(), "volunteerName")
                if len(volunteer_name) > 80:
                    raise ValueError("'volunteerName' must be 80 characters or fewer")
                with LOCK:
                    data = _read_data()
                    assignment = _find_one(data["assignments"], assignment_id)
                    if assignment is None:
                        return self._send(404, {"error": "Pickup assignment not found"})
                    if assignment["status"] != "OPEN":
                        return self._send(409, {"error": "Pickup cancelled" if assignment["status"] == "CANCELLED" else "Another volunteer already claimed this pickup"})
                    assignment["status"] = "CLAIMED"
                    assignment["volunteerName"] = volunteer_name
                    assignment["claimedAt"] = datetime.now(timezone.utc).isoformat()
                    assignment["version"] = int(assignment.get("version", 1)) + 1
                    _write_data(data)
                    return self._send(200, assignment)
            except (KeyError, TypeError, ValueError) as error:
                return self._send(400, {"error": str(error)})
            except Exception as error:
                print(f"Pickup claim failed: {type(error).__name__}: {error}")
                return self._send(500, {"error": "Could not claim this pickup"})
        if path == "/seed-data":
            with LOCK:
                _write_data(_initial_data())
            return self._send(200, {
                "message": "Simulated demo data reset",
                "collectionPoints": len(COLLECTION_POINTS),
                "shelterRequests": len(SHELTER_REQUESTS),
                "totalInventory": sum(point["inventory"] for point in COLLECTION_POINTS),
                "totalDemand": sum(request["quantity"] for request in SHELTER_REQUESTS),
                "dataOrigin": "SIMULATED",
            })

        key, record_id = self._route()
        if not key or record_id is not None:
            return self._send(404, {"error": "Route not found"})
        try:
            body = self._body()
            with LOCK:
                data = _read_data()
                if key == "collectionPoints":
                    item = {
                        "id": f"cp-{uuid.uuid4().hex[:10]}",
                        "name": _valid_text(body, "name"),
                        "location": _valid_text(body, "location"),
                        "inventory": _valid_count(body, "inventory", allow_zero=True),
                        "latitude": _valid_coordinate(body, "latitude", -90, 90),
                        "longitude": _valid_coordinate(body, "longitude", -180, 180),
                        "version": 1,
                        "dataOrigin": "SIMULATED",
                    }
                else:
                    priority = str(body.get("priority", "MEDIUM")).upper()
                    if priority not in PRIORITIES:
                        raise ValueError("'priority' must be CRITICAL, HIGH, or MEDIUM")
                    item = {
                        "id": f"sh-{uuid.uuid4().hex[:10]}",
                        "name": _valid_text(body, "name"),
                        "location": _valid_text(body, "location"),
                        "quantity": _valid_count(body, "quantity"),
                        "priority": priority,
                        "latitude": _valid_coordinate(body, "latitude", -90, 90),
                        "longitude": _valid_coordinate(body, "longitude", -180, 180),
                        "status": "PENDING",
                        "version": 1,
                        "dataOrigin": "SIMULATED",
                    }
                data[key].append(item)
                _write_data(data)
            return self._send(201, item)
        except (ValueError, TypeError) as error:
            return self._send(400, {"error": str(error)})

    def do_PUT(self):
        key, record_id = self._route()
        if not key or record_id is None:
            return self._send(404, {"error": "Route not found"})
        try:
            body = self._body()
            with LOCK:
                data = _read_data()
                item = _find_one(data[key], record_id)
                if item is None:
                    return self._send(404, {"error": "Record not found"})
                if "expectedVersion" in body and body["expectedVersion"] != item.get("version", 1):
                    return self._send(409, {"error": "Record changed. Refresh and try again."})
                updated = dict(item)
                if "name" in body:
                    updated["name"] = _valid_text(body, "name")
                if "location" in body:
                    updated["location"] = _valid_text(body, "location")
                if key == "collectionPoints" and "inventory" in body:
                    updated["inventory"] = _valid_count(body, "inventory", allow_zero=True)
                if key == "shelterRequests":
                    if "quantity" in body:
                        quantity = _valid_count(body, "quantity")
                        if quantity < int(item.get("allocatedQuantity", 0)):
                            raise ValueError("Quantity cannot be lower than already allocated blankets")
                        updated["quantity"] = quantity
                    if "priority" in body:
                        priority = str(body["priority"]).upper()
                        if priority not in PRIORITIES:
                            raise ValueError("'priority' must be CRITICAL, HIGH, or MEDIUM")
                        updated["priority"] = priority
                    allocated = int(updated.get("allocatedQuantity", 0))
                    requested = int(updated.get("quantity", 0))
                    updated["status"] = (
                        "FULFILLED" if allocated == requested
                        else "PARTIALLY_FULFILLED" if allocated > 0
                        else "PENDING"
                    )
                    if "archived" in body or item.get("status") == "ARCHIVED":
                        updated["status"] = archive_status(item, body)
                updated["version"] = int(item.get("version", 1)) + 1
                data[key][data[key].index(item)] = updated
                _write_data(data)
            return self._send(200, updated)
        except (ValueError, TypeError) as error:
            return self._send(400, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description="Run the local Blanket Run preview")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: loopback only)")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), BlanketRunHandler)
    print(f"Blanket Run local preview: http://{args.host}:{args.port}")
    print(f"API and static UI share this server; simulated state file: {DATA_FILE}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local preview.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
