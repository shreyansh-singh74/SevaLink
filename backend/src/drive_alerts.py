"""Fan out a published drive's pickups to verified private Telegram chats."""
import json
import time

import drive_store
import telegram_bot
from drive_chat import offers


def _read(table, key):
    return drive_store.read(table, key) or {}


def _people(state):
    return {p["id"]: p for p in state["people"] if p.get("telegram") and p.get("telegramId")
            and not p.get("telegramStopped")}


def _assigned(state, person):
    return {t["id"] for t in state["trips"]
            if t["personId"] == person["id"] and t["status"] == "ASSIGNED"}


def _loads(state, person):
    if not state.get("broadcast") or not person["available"]:
        return {}
    return {(o["collectionPointId"], o["shelterRequestId"]): o["quantity"]
            for o in offers(state, person)}


def _notification(before, after, latest, prev, person, current):
    # A second coordinator edit may already have landed. Only announce work
    # that is still actionable, even if a more recent drive version exists.
    assigned = _assigned(after, person) - _assigned(before, prev)
    if assigned & _assigned(latest, current):
        return "A pickup has been assigned to you.", "View my trips", "br:mine"
    if not latest.get("broadcast") or not after.get("broadcast"):
        return None
    # A partial claim reducing the remaining load should not ping everyone.
    previous = _loads(before, prev)
    changed = {key for key, n in _loads(after, person).items() if n > previous.get(key, 0)}
    if changed and (latest["version"] == after["version"] or changed.intersection(_loads(latest, current))):
        return "New blanket pickups are available.", "Choose a pickup", "br:offers"
    return None


def _fanout(table, record, context):
    stream = record["dynamodb"]
    if record.get("eventName") != "MODIFY" or not all(
            img in stream and "data" in stream[img] for img in ("OldImage", "NewImage")):
        return
    before, after = (json.loads(stream[img]["data"]["S"]) for img in ("OldImage", "NewImage"))
    if after.get("closed") or not _people(after):
        return
    latest = drive_store.load(table, after["id"])
    if not latest or latest["closed"]:
        return
    old_people, now_people = _people(before), _people(latest)
    token = None
    failed = False
    for key, person in _people(after).items():
        prev, current = old_people.get(key), now_people.get(key)
        user = person["telegramId"]
        if not prev or not current or not current["available"] or not person["available"]:
            continue
        if prev["telegramId"] != user or current["telegramId"] != user:
            continue
        notice = _notification(before, after, latest, prev, person, current)
        if not notice:
            continue
        # A single ordered checkpoint per drive and member. Only successful
        # deliveries advance it, so retrying a batch skips earlier recipients.
        checkpoint = f'alert/{after["id"]}/{key}'
        if _read(table, checkpoint).get("sent", 0) >= after["version"]:
            continue
        if context and context.get_remaining_time_in_millis() < 6000:
            raise RuntimeError("Resume remaining recipients")
        if _read(table, "chat/" + user).get("driveId") != after["id"]:
            continue
        if token is None:
            result = telegram_bot.ssm.get_parameter(Name=telegram_bot.PARAMETER, WithDecryption=True)
            token = json.loads(result["Parameter"]["Value"])["token"]
        text, label, action = notice
        prefix = "Rehearsal · " if latest.get("simulated") else ""
        payload = {"chat_id": int(user), "text": f'{prefix}{latest["name"]}\n{text}\n/stop to leave',
                   "link_preview_options": {"is_disabled": True},
                   "reply_markup": {"inline_keyboard": [[{"text": label, "callback_data": action}]]}}
        try:
            telegram_bot._telegram(token, "sendMessage", payload)
        except Exception:
            # Never log exceptions that could contain the Telegram URL.
            failed = True
            continue
        table.put_item(Item={"id": checkpoint, "sent": after["version"],
                             "expiresAt": int(time.time()) + 86400})
    if failed:
        raise RuntimeError("Retry pending Telegram deliveries")


def handler(event, context):
    table = drive_store.table()
    for record in event["Records"]:
        try:
            _fanout(table, record, context)
        except Exception as error:
            print("Drive alert retry", type(error).__name__)
            return {"batchItemFailures": [{"itemIdentifier": record["dynamodb"]["SequenceNumber"]}]}
    return {"batchItemFailures": []}
