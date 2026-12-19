#!/usr/bin/env python3
"""Dependency-free local API and static UI for the Blanket Run prototype.

The route names and JSON responses match the API Gateway routes in template.yaml.
Local records are persisted under backend/.local/ and are all demo data.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import threading
import uuid
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
WEB = ROOT / "frontend"
sys.path.insert(0, str(SRC))

from demo_data import COLLECTION_POINTS, SHELTER_REQUESTS  # noqa: E402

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
    }


def _read_data():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        data = _initial_data()
        _write_data(data)
        return data
    with DATA_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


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
            index = WEB / "index.html"
            if not index.exists():
                return self._send(404, "Frontend not found", "text/plain; charset=utf-8")
            return self._send(200, index.read_bytes(), "text/html; charset=utf-8")
        if path == "/health":
            return self._send(200, {"ok": True, "mode": "local", "dataOrigin": "SIMULATED"})

        key, record_id = self._route()
        if not key:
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

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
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
                        "latitude": float(body.get("latitude", 0)),
                        "longitude": float(body.get("longitude", 0)),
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
                        "latitude": float(body.get("latitude", 0)),
                        "longitude": float(body.get("longitude", 0)),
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
                updated = dict(item)
                if "name" in body:
                    updated["name"] = _valid_text(body, "name")
                if "location" in body:
                    updated["location"] = _valid_text(body, "location")
                if key == "collectionPoints" and "inventory" in body:
                    updated["inventory"] = _valid_count(body, "inventory", allow_zero=True)
                if key == "shelterRequests":
                    if "quantity" in body:
                        updated["quantity"] = _valid_count(body, "quantity")
                    if "priority" in body:
                        priority = str(body["priority"]).upper()
                        if priority not in PRIORITIES:
                            raise ValueError("'priority' must be CRITICAL, HIGH, or MEDIUM")
                        updated["priority"] = priority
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
