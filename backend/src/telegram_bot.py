"""Private Telegram replies for the Blanket Run demo. Never log payloads or URLs."""

import base64
import hmac
import json
import re
import os
from http.client import HTTPSConnection

import boto3

from volunteers import process


ssm = boto3.client("ssm")
PARAMETER = "/blanket-run/dev/telegram"
COMMAND = re.compile(r"/(?:start(?: [A-Za-z0-9_-]{1,64})?|offers|mine)")
TASK = r"as-[A-Za-z0-9_-]{1,24}"
CARRY = re.compile(rf"/carry ({TASK}:\d{{1,8}}) (\d{{1,10}})")
BUTTON = re.compile(
    rf"/(?:offers|mine)(?::\d{{1,6}})?|(?:view|claim):{TASK}|(?:collect|deliver):{TASK}(?::\d{{1,8}})?"
    rf"|(?:problem|release):{TASK}:\d{{1,8}}|take:{TASK}:\d{{1,8}}:\d{{1,10}}"
    rf"|eta:{TASK}:\d{{1,8}}:\d{{1,10}}:(?:10|20|30|45|60|90|120)"
)


def _reply(status):
    return {"statusCode": status, "body": "OK" if status == 200 else "Unavailable"}


def _telegram(token, method, data):
    # A bot token is part of the request path. Do not expose exceptions or
    # follow redirects. A permanent failure (e.g., blocked bot) needs no retry.
    connection = HTTPSConnection("api.telegram.org", timeout=4)
    try:
        connection.request("POST", f"/bot{token}/{method}", json.dumps(data),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status == 429 or response.status >= 500:
            raise RuntimeError("Telegram temporarily unavailable")
        if response.status != 200 or not json.load(response).get("ok"):
            print("Telegram rejected", method, response.status)
    finally:
        connection.close()


def _dispatch(update, token):
    update_id = update.get("update_id")
    callback = update.get("callback_query")
    event = callback if callback is not None else update.get("message")
    if type(update_id) is not int or not isinstance(event, dict):
        return
    sender = event.get("from") or {}
    message = event.get("message") if callback is not None else event
    if not isinstance(message, dict) or sender.get("is_bot"):
        return
    chat = message.get("chat") or {}
    user_id = sender.get("id")
    if type(user_id) is not int or chat.get("type") != "private" or chat.get("id") != user_id:
        return

    if callback is not None:
        if not callback.get("id"):
            return
        try:
            _telegram(token, "answerCallbackQuery", {"callback_query_id": callback["id"]})
        except Exception:
            # An expired callback must not prevent processing the action.
            print("Telegram callback acknowledgement unavailable")
        action = callback.get("data")
        if not isinstance(action, str) or not (BUTTON.fullmatch(action) or re.fullmatch(r'br:[A-Za-z0-9:_-]{1,61}',action)):
            return
    else:
        action = message.get("text")
        if not isinstance(action, str):
            return
        action = action.strip()
        carry = CARRY.fullmatch(action)
        if carry:
            action = f"take:{carry[1]}:{carry[2]}"
        elif re.fullmatch(r'BR[A-Z2-9]{12}',action.upper()):
            action='/start '+action.upper()
        elif action!='/stop' and not COMMAND.fullmatch(action):
            action = "/start"

    response=None
    if os.getenv('DRIVES_TABLE') and (action.startswith(('/start','br:')) or action in ('/stop','/mine','/offers')):
        import drive_join
        response=drive_join.process(str(user_id),action,str(sender.get('first_name') or ''))
    text,buttons=response or process(str(user_id),action,str(update_id))
    payload = {"chat_id": user_id, "text": text, "link_preview_options": {"is_disabled": True}}
    if buttons:
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": label, "callback_data": value}] for label, value in buttons]
        }
    _telegram(token, "sendMessage", payload)
    if callback and action.startswith("br:") and message.get("message_id"):
        # Retire the keyboard only after sending the replacement controls.
        try:
            _telegram(token, "editMessageReplyMarkup", {
                "chat_id": user_id, "message_id": message["message_id"],
                "reply_markup": {"inline_keyboard": []},
            })
        except Exception:
            # The drive and trip version checks also protect old buttons.
            print("Telegram keyboard cleanup unavailable")


def handler(event, context):
    """Accept only authenticated API Gateway v2 Telegram POST requests."""
    if event.get("requestContext", {}).get("http", {}).get("method") != "POST":
        return _reply(405)
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    supplied = headers.get("x-telegram-bot-api-secret-token")
    if not isinstance(supplied, str) or not supplied or not supplied.isascii():
        return _reply(403)
    try:
        result = ssm.get_parameter(Name=PARAMETER, WithDecryption=True)
        config = json.loads(result["Parameter"]["Value"])
        if not hmac.compare_digest(config["secret"], supplied):
            return _reply(403)
        token = config["token"]
        if not token:
            return _reply(503)
    except Exception:
        print("Telegram configuration unavailable")
        return _reply(503)

    try:
        body = event.get("body")
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True)
        update = json.loads(body)
        if not isinstance(update, dict):
            return _reply(400)
    except (TypeError, ValueError):
        return _reply(400)
    try:
        _dispatch(update, token)
    except Exception as error:
        print("Telegram processing failed", type(error).__name__)
        return _reply(503)
    return _reply(200)
