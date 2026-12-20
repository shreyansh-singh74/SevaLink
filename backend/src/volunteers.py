"""Private Telegram identities and conditional transitions on the shared pickup table."""
import hashlib
import json
import os
import secrets
import time
from datetime import datetime, timezone, timedelta

import boto3
from botocore.exceptions import ClientError

db = boto3.resource("dynamodb")
people = db.Table(os.environ["VOLUNTEERS_TABLE"])
tasks = db.Table(os.environ["ASSIGNMENTS_TABLE"])


def code_key(code):
    return "invite#" + hashlib.sha256(code.encode()).hexdigest()


def invite(event, context):
    code = secrets.token_urlsafe(18)
    expires = int(time.time()) + 900
    volunteer = "V-" + secrets.token_hex(6).upper()
    people.put_item(Item={"id": code_key(code), "volunteerId": volunteer, "expiresAt": expires},
                    ConditionExpression="attribute_not_exists(id)")
    return {"statusCode": 201, "headers": {"Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"},
            "body": json.dumps({"volunteerId": volunteer, "code": code, "expiresAt": expires})}


def redeem(key, code):
    token = code_key(code)
    row = people.get_item(Key={"id": token}, ConsistentRead=True).get("Item")
    if not row or row["expiresAt"] <= int(time.time()):
        return None
    try:
        db.meta.client.transact_write_items(TransactItems=[
            {"Delete": {"TableName": people.name, "Key": {"id": token},
                        "ConditionExpression": "expiresAt > :now AND volunteerId = :v",
                        "ExpressionAttributeValues": {":now": int(time.time()), ":v": row["volunteerId"]}}},
            {"Put": {"TableName": people.name, "Item": {"id": key, "volunteerId": row["volunteerId"]},
                     "ConditionExpression": "attribute_not_exists(id)"}},
        ])
    except ClientError as err:
        if err.response["Error"]["Code"] == "TransactionCanceledException":
            return None
        raise
    return row["volunteerId"]


def choices(mine, volunteer):
    rows = []
    args = {"ConsistentRead": True}
    while True:
        page = tasks.scan(**args)
        rows.extend(r for r in page["Items"] if (r.get("volunteerId") == volunteer if mine
                    else r.get("status") == "OPEN"))
        if not page.get("LastEvaluatedKey"):
            break
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    rows.sort(key=lambda r: (r["status"] == "DELIVERED", r["priority"], r["id"]))
    return rows


MENU = [("Open offers", "/offers"), ("My pickups", "/mine")]
IST = timezone(timedelta(hours=5, minutes=30))
STALE = "This pickup changed or is unavailable. Refresh your offers or pickups."
PAGE = 6


def describe(row):
    return (f'{row["quantity"]} blankets · {row.get("priority", "")} · {row["id"][-6:]}\n'
            f'{row["collectionPointName"][:90]} → {row["shelterName"][:90]}')


def listing(mine, volunteer, page):
    rows = choices(mine, volunteer)
    last = max(0, (len(rows)-1)//PAGE)
    page = min(page, last)
    lines, buttons = [], []
    for i, row in enumerate(rows[page*PAGE:(page+1)*PAGE], 1):
        lines.append(f'{i}. {describe(row)} · {row["status"]}')
        buttons.append((f'View {i} · {row["quantity"]} blankets', 'view:' + row["id"]))
    command = "/mine" if mine else "/offers"
    if page:
        buttons.append(("Previous", f"{command}:{page-1}"))
    if page < last:
        buttons.append(("Next", f"{command}:{page+1}"))
    if last:
        lines.append(f"Page {page+1} of {last+1}")
    return "\n".join(lines) or "No matching pickups.", buttons + MENU


def pins(row):
    links = []
    for label, table, key in [("Collect", "COLLECTION_POINTS_TABLE", "collectionPointId"),
                              ("Deliver", "SHELTER_REQUESTS_TABLE", "shelterRequestId")]:
        if not row.get(key) or not os.environ.get(table):
            continue
        place = db.Table(os.environ[table]).get_item(Key={"id": row[key]}).get("Item", {})
        if "latitude" in place and "longitude" in place:
            links.append(f'{label}: https://www.google.com/maps/search/?api=1&query={place["latitude"]},{place["longitude"]}')
    return links


def deadline(row):
    value = row.get("receivingUntil")
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone(IST)


def fits(row, amount):
    minimum = max(1, int(row.get("minimumLoad") or 1))
    left = int(row["quantity"]) - amount
    return amount >= minimum and (left == 0 or left >= minimum)


def detail(row):
    ref = f'{row["id"]}:{row["version"]}'
    lines = [describe(row), *pins(row)]
    buttons = []
    cutoff = deadline(row)
    if cutoff:
        lines.append(f"Receive by {cutoff:%d %b %H:%M} IST")
    if row.get("expectedArrival"):
        arrival = datetime.fromisoformat(row["expectedArrival"]).astimezone(IST)
        lines.append(f"Expected arrival {arrival:%d %b %H:%M} IST")
    if row.get("problem"):
        lines.append("Coordinator alerted: " + row["problem"])
    if row["status"] == "OPEN":
        total = int(row["quantity"])
        minimum = max(1, int(row.get("minimumLoad") or 1))
        if cutoff and datetime.now(IST) >= cutoff:
            return "\n".join(lines + ["Receiving window closed. Contact the coordinator."]), MENU
        if total < minimum:
            return "\n".join(lines + ["Below minimum load. Ask the coordinator to regroup this pickup."]), MENU
        lines.append(f"Choose how many you can carry. Minimum load and remainder: {minimum}.")
        for n in sorted({minimum, 5, 10, 20, 40, total}):
            if fits(row, n):
                buttons.append((f"{'Review' if cutoff else 'Claim'} {n} · {total-n} left", f"take:{ref}:{n}"))
        lines.append(f"For another quantity, replace N in /carry {ref} N")
    elif row["status"] == "CLAIMED":
        buttons.extend([("Collected", "collect:" + ref), ("I cannot make it", "release:" + ref)])
    elif row["status"] == "PICKED_UP":
        buttons.append(("Delivered", "deliver:" + ref))
    if row["status"] in ("CLAIMED", "PICKED_UP") and not row.get("problem"):
        buttons.append(("Report problem", "problem:" + ref))
    return "\n".join(lines), buttons + MENU


def put(table, item):
    return {"Put": {"TableName": table.name, "Item": item, "ConditionExpression": "attribute_not_exists(id)"}}


def commit(old, updated, child, receipt_id, volunteer):
    # All changes are to already reserved stock. Never debit or credit the hub here.
    target = child or updated
    write = {"TableName": tasks.name, "Item": updated,
             "ConditionExpression": "#s = :before AND #v = :version AND quantity = :quantity",
             "ExpressionAttributeNames": {"#s": "status", "#v": "version"},
             "ExpressionAttributeValues": {":before": old["status"], ":version": old["version"],
                                           ":quantity": old["quantity"]}}
    if old["status"] != "OPEN":
        write["ConditionExpression"] += " AND volunteerId = :who"
        write["ExpressionAttributeValues"][":who"] = volunteer
    operations = [{"Put": write}, put(people, {"id": receipt_id, "taskId": target["id"],
                                             "expiresAt": int(time.time()) + 86400})]
    if child:
        operations.append(put(tasks, child))
    try:
        db.meta.client.transact_write_items(TransactItems=operations)
    except ClientError as err:
        if err.response["Error"]["Code"] in ("TransactionCanceledException", "TransactionConflictException"):
            return False
        raise
    return True


def transition(volunteer, action, update_id):
    op, task, *args = action.split(":")
    receipt_id = f"action#{volunteer}#{update_id}"
    if op != "view":
        receipt = people.get_item(Key={"id": receipt_id}, ConsistentRead=True).get("Item")
        if receipt:
            return "Already recorded. Check My pickups for the latest state.", MENU
    row = tasks.get_item(Key={"id": task}, ConsistentRead=True).get("Item")
    if not row or (row["status"] != "OPEN" and row.get("volunteerId") != volunteer):
        return STALE, MENU
    if op == "view":
        return detail(row)
    # Old pre-version buttons could only be issued on the original sequence.
    version = int(args[0]) if args else {"claim": 1, "collect": 2, "deliver": 3}.get(op)
    if row["version"] != version:
        return STALE, MENU
    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    new = dict(row, version=version + 1, lastBotUpdate=update_id)
    child = None
    if op in ("claim", "take", "eta") and row["status"] == "OPEN":
        amount = int(row["quantity"]) if op == "claim" else int(args[1])
        if not fits(row, amount):
            return "Choose a load that fits and leaves either zero or a valid remainder.", [("Review load", "view:"+task)] + MENU
        cutoff = deadline(row)
        eta = None
        if cutoff:
            if op != "eta":
                if cutoff <= now:
                    return "Receiving window closed.", MENU
                return (f"{describe(row)}\nClaim {amount}. Receive by {cutoff:%d %b %H:%M} IST. "
                        "Confirm your expected arrival from now.",
                        [(f"In {n} min", f"eta:{task}:{version}:{amount}:{n}") for n in (10, 20, 30, 45, 60, 90, 120)] + MENU)
            eta = now + timedelta(minutes=int(args[2]))
            if eta > cutoff:
                return "Arrival would be too late. No claim made. Choose another pickup.", MENU
        claimed = dict(new, quantity=amount, status="CLAIMED", volunteerId=volunteer,
                       volunteerName=volunteer, claimedAt=stamp)
        if eta:
            claimed["expectedArrival"] = eta.isoformat(timespec="seconds")
        remaining = int(row["quantity"]) - amount
        if remaining:
            new["quantity"] = remaining
            child = dict(claimed, id="as-" + secrets.token_hex(10), parentAssignmentId=task, version=1, createdAt=stamp)
        else:
            new = claimed
        message = f"Claimed {amount}. {remaining} left on this offer."
    elif op == "release" and row["status"] == "CLAIMED":
        for name in ("volunteerId", "volunteerName", "claimedAt", "expectedArrival", "problem", "problemAt"):
            new.pop(name, None)
        new.update(status="OPEN", releasedAt=stamp)
        message = "Reopened for another volunteer. The blankets remain reserved."
    elif op == "collect" and row["status"] == "CLAIMED":
        if deadline(row) and deadline(row) <= now:
            return "Receiving window closed. Contact your coordinator or release this pickup.", detail(row)[1]
        new.update(status="PICKED_UP", pickedUpAt=stamp)
        message = "Collected. The blankets are now in transit."
    elif op == "deliver" and row["status"] == "PICKED_UP":
        new.update(status="DELIVERED", deliveredAt=stamp)
        message = "Delivery reported. Awaiting shelter confirmation."
    elif op == "problem" and row["status"] in ("CLAIMED", "PICKED_UP"):
        new.update(problem="Volunteer needs help " + ("in transit" if row["status"] == "PICKED_UP" else "before collection"), problemAt=stamp)
        message = "Flagged on the coordinator dashboard. Contact your coordinator directly."
    else:
        return STALE, MENU
    if not commit(row, new, child, receipt_id, volunteer):
        return STALE, MENU
    if op == "release":
        return message, MENU
    text, buttons = detail(child or new)
    return message + "\n" + text, buttons


def process(sender, action, update_id):
    key = "telegram#" + sender
    user = people.get_item(Key={"id": key}, ConsistentRead=True).get("Item")
    volunteer = user and user["volunteerId"]
    if not volunteer and action.startswith("/start "):
        volunteer = redeem(key, action[7:].strip())
    if not volunteer:
        return "Paste the BR team code from your coordinator here, or open your team invitation and tap Start.", []
    prefix = f"SevaLink demo · {volunteer}\nSimulated only. Do not travel.\n"
    if action.startswith("/start as-") and user:
        action = "view:" + action[7:]
    if action.startswith("/start"):
        return prefix + "Your Telegram account is linked. Choose a task.", MENU
    if action.startswith(("/offers", "/mine")):
        command, _, page = action.partition(":")
        text, buttons = listing(command == "/mine", volunteer, int(page or 0))
    elif ":" in action:
        text, buttons = transition(volunteer, action, update_id)
    else:
        return prefix + "Choose a task.", MENU
    return prefix + text, buttons
