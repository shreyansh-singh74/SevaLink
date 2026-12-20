"""Reviewable priority changes. Release and replace open reservations in one commit."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json

from botocore.exceptions import ClientError

import assignments as store
from allocation_engine import _window_open, propose_allocation


class Stale(Exception):
    pass


def stock_field(point):
    return "usableInventory" if "usableInventory" in point else "inventory"


def snapshot():
    points = store._scan_all(store.collection_points_table)
    requests = store._scan_all(store.shelter_requests_table)
    jobs = [j for j in store._scan_all(store.assignments_table) if j.get("status") == "OPEN"]
    return points, requests, jobs


def preview(points, requests, jobs):
    """Spend free stock first. Displace medium before high and never displace a peer."""
    hubs = {p["id"]: dict(p) for p in points}
    needs = {r["id"]: dict(r) for r in requests}
    baseline = propose_allocation(points, requests)
    tiers = baseline["summary"]["byPriority"]
    now = datetime.now(timezone.utc)
    actionable = Counter()
    for shortage in baseline["unfilledRequests"]:
        req = needs[shortage["shelterRequestId"]]
        if _window_open(req.get("receivingUntil"), now):
            actionable[shortage["priority"]] += shortage["quantity"]
    critical = actionable["CRITICAL"]
    high = actionable["HIGH"]
    released = {}
    for priority in ("MEDIUM", "HIGH"):
        shortage = critical + high if priority == "MEDIUM" else critical
        candidates = [job for job in jobs if job["status"] == "OPEN"
                      and needs[job["shelterRequestId"]]["priority"] == priority]
        # Prefer whole jobs that fit the gap. Reallocate any surplus from the last job.
        while shortage > 0 and candidates:
            job = min(candidates, key=lambda j: (
                abs(j["quantity"] - shortage), j["quantity"], j["shelterRequestId"], j["id"]))
            candidates.remove(job)
            hub = hubs[job["collectionPointId"]]
            req = needs[job["shelterRequestId"]]
            amount = int(job["quantity"])
            if not 0 < amount <= req.get("allocatedQuantity", 0):
                raise Stale
            hub[stock_field(hub)] += amount
            req["allocatedQuantity"] -= amount
            req["status"] = "PARTIALLY_FULFILLED" if req["allocatedQuantity"] else "PENDING"
            released[job["id"]] = int(job["version"])
            shortage -= amount
            critical = max(0, critical - amount)

    plan = propose_allocation(hubs.values(), needs.values())
    # A newly available load may still be too small or at the wrong depot.
    # Never cancel work unless it actually improves higher-priority coverage.
    revised = plan["summary"]["byPriority"]
    if released and tuple(revised[t]["unfilled"] for t in ("CRITICAL", "HIGH")) >= tuple(
        tiers[t]["unfilled"] for t in ("CRITICAL", "HIGH")
    ):
        return preview(points, requests, [])
    after = Counter({rid: int(row.get("allocatedQuantity", 0)) for rid, row in needs.items()})
    for job in plan["assignments"]:
        after[job["shelterRequestId"]] += job["quantity"]
    plan["changes"] = []
    for row in sorted(requests, key=lambda r: (r["priority"], r["id"])):
        before = int(row.get("allocatedQuantity", 0))
        if before != after[row["id"]]:
            plan["changes"].append({
                "shelterRequestId": row["id"], "shelterName": row["name"],
                "priority": row["priority"], "before": before, "after": after[row["id"]],
            })
    plan["releasedIds"] = sorted(released)
    plan["inputVersions"]["openAssignments"] = released
    plan["inputVersions"]["shelterRequests"] = {r["id"]: int(r["version"]) for r in requests}
    plan["ordinaryShortfall"] = {key: value["unfilled"] for key, value in tiers.items()}
    return plan, hubs, needs


def conditional_write(table, row, changes):
    """Each hub/request may be credited and debited. Write only its final state."""
    args = {"TableName": table.name, "Key": {"id": row["id"]},
            "ConditionExpression": "#v = :old", "ExpressionAttributeNames": {"#v": "version"},
            "ExpressionAttributeValues": {":old": row["version"]}}
    if not changes:
        return {"ConditionCheck": args}
    parts = ["#v = :next"]
    args["ExpressionAttributeValues"][":next"] = row["version"] + 1
    for key, value in changes.items():
        args["ExpressionAttributeNames"]["#" + key] = key
        args["ExpressionAttributeValues"][":" + key] = value
        parts.append(f"#{key} = :{key}")
    args["UpdateExpression"] = "SET " + ", ".join(parts)
    return {"Update": args}


def transaction(key, reason, digest, plan, hubs, needs, points, requests, jobs):
    # Reuse assignment and retry marker generation. Ordinary point/request writes
    # assume no released inventory, so replace them with checks on the real rows.
    ordinary, result = store._build_approval_transaction(key, plan, hubs.values(), needs.values())
    ops = [op for op in ordinary if "Put" in op]
    result.update(reason=reason, releasedIds=plan["releasedIds"], changes=plan["changes"])
    marker = ops[0]["Put"]["Item"]
    marker.update(result=store._to_dynamo(result), emergencyDigest=digest)
    touched = set()
    for job in jobs:
        if job["id"] not in plan["releasedIds"]:
            continue
        touched.add(job["shelterRequestId"])
        update = conditional_write(store.assignments_table, job, {
            "status": "CANCELLED", "releaseReason": reason, "cancelledAt": result["approvedAt"],
        })
        update["Update"]["ConditionExpression"] += " AND #status = :open"
        update["Update"]["ExpressionAttributeValues"][":open"] = "OPEN"
        ops.append(update)
    for job in plan["assignments"]:
        hub = hubs[job["collectionPointId"]]
        hub[stock_field(hub)] -= job["quantity"]
        req = needs[job["shelterRequestId"]]
        req["allocatedQuantity"] = req.get("allocatedQuantity", 0) + job["quantity"]
        touched.add(req["id"])
    for row in points:
        field = stock_field(row)
        final = hubs[row["id"]][field]
        if final < 0:
            raise Stale
        ops.append(conditional_write(store.collection_points_table, row,
                                     {field: final} if final != row[field] else {}))
    for row in requests:
        changes = {}
        if row["id"] in touched:
            total = needs[row["id"]]["allocatedQuantity"]
            if not 0 <= total <= row["quantity"]:
                raise Stale
            status = "FULFILLED" if total == row["quantity"] else ("PARTIALLY_FULFILLED" if total else "PENDING")
            changes = {"allocatedQuantity": total, "status": status}
        ops.append(conditional_write(store.shelter_requests_table, row, changes))
    if len(ops) > 100:
        raise store.RequestError("Emergency plan exceeds 100 transaction actions. Reduce the drive size.")
    return ops, result


def replay(key, digest):
    row = store.assignments_table.get_item(Key={"id": store._marker_id(key)}, ConsistentRead=True).get("Item")
    if row is None:
        return None
    if row.get("emergencyDigest") != digest:
        raise Stale
    return store._response(200, {**row["result"], "idempotentReplay": True})


def handler(event, context):
    if store._method(event) == "OPTIONS":
        return store._response(204, {})
    if store._method(event) != "POST":
        return store._response(405, {"error": "POST required"})
    try:
        path = store._path(event).rstrip("/")
        if path.endswith("/emergency-preview"):
            return store._response(200, preview(*snapshot())[0])
        if not path.endswith("/emergency-approvals"):
            return store._response(404, {"error": "Unknown route"})
        body = store._body(event)
        reason = store._required_text(body, "reason", maximum=300)
        key = "emergency:" + store._request_idempotency_key(event, body)
        submitted = body.get("proposal")
        if not isinstance(submitted, dict):
            raise store.RequestError("Submit the reviewed proposal")
        digest = hashlib.sha256(json.dumps([submitted, reason], sort_keys=True).encode()).hexdigest()
        prior = replay(key, digest)
        if prior:
            return prior
        rows = snapshot()
        plan, hubs, needs = preview(*rows)
        if plan != submitted:
            raise Stale
        if not plan["releasedIds"]:
            raise store.RequestError("No lower-priority pickups to move. Use ordinary allocation.")
        ops, result = transaction(key, reason, digest, plan, hubs, needs, *rows)
        try:
            store.client.transact_write_items(TransactItems=ops)
        except ClientError as error:
            if error.response["Error"]["Code"] not in {"TransactionCanceledException", "TransactionConflictException"}:
                raise
            prior = replay(key, digest)
            if prior:
                return prior
            raise Stale from error
        return store._response(201, result)
    except Stale:
        return store._response(409, {"code": "STALE_PROPOSAL", "error": "Drive changed. Review a new comparison."})
    except store.RequestError as error:
        return store._response(400, {"error": str(error)})
    except Exception:
        store.logger.exception("Emergency allocation failed")
        return store._response(500, {"error": "Could not process the emergency plan"})
