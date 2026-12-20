#!/usr/bin/env python3
"""Connect a dedicated BotFather bot to the deployed Blanket Run demo."""

import getpass
import json
import os
import re
import secrets
import subprocess
import sys
import warnings
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

REGION = "ap-south-1"
STACK = "blanket-run-dev"
PARAMETER = "/blanket-run/dev/telegram"


class SetupError(Exception):
    """A message safe to display without provider details."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def aws(*args, data=None):
    result = subprocess.run(
        ["aws", "--region", REGION, "--output", "json", "--no-cli-pager", *args],
        input=data, capture_output=True, text=True, timeout=45,
        env={**os.environ, "AWS_PAGER": "", "AWS_CLI_AUTO_PROMPT": "off"},
    )
    if result.returncode:
        raise SetupError(f"AWS {args[0]} {args[1]} failed. Check the profile, deployment and permissions.")
    return json.loads(result.stdout)


def telegram(token, method, **fields):
    request = Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(fields).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            reply = json.load(response)
        if reply.get("ok"):
            return reply["result"]
    except HTTPError as error:
        try:
            payload = json.load(error)
            description = payload.get("description", "")
            retry = payload.get("parameters", {}).get("retry_after")
        except (ValueError, AttributeError):
            description, retry = "", None
        detail = "Check the bot settings."
        if isinstance(retry, int):
            detail = f"Retry after {retry} seconds."
        elif "resolve host" in description.lower():
            detail = "Telegram could not resolve the webhook hostname."
        elif "bad webhook" in description.lower():
            detail = "Telegram rejected the webhook URL or certificate."
        elif "secret token" in description.lower():
            detail = "Telegram rejected the webhook secret format."
        elif error.code == 401:
            detail = "Check whether the bot token was revoked."
        raise SetupError(f"Telegram {method} returned HTTP {error.code}. {detail}") from None
    except (URLError, TimeoutError, OSError) as error:
        raise SetupError(f"Telegram {method} connection failed ({type(error).__name__}).") from None
    raise SetupError(f"Telegram {method} failed. Check the bot and network, then retry.")


def main():
    if sys.argv[1:] in (["--retry"], ["--check"]):
        # Use the SDK to keep the saved credentials inside this process.
        import boto3
        session = boto3.Session(region_name=REGION)
        outputs = session.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]
        endpoint = next(item["OutputValue"] for item in outputs if item["OutputKey"] == "TelegramEndpoint")
        settings = json.loads(session.client("ssm").get_parameter(Name=PARAMETER, WithDecryption=True)["Parameter"]["Value"])
        token = settings["token"]
        username = telegram(token, "getMe").get("username")
        if username != "BlanketRunIndiaBot" or endpoint != "https://ij9zklmg69.execute-api.ap-south-1.amazonaws.com/telegram":
            raise SetupError("Unexpected bot or endpoint. Run the interactive setup.")
        info = telegram(token, "getWebhookInfo")
        if sys.argv[1:] == ["--check"]:
            if info.get("url") != endpoint:
                raise SetupError("Webhook is not connected to the demo stack.")
            print(f"@{username} webhook matches the demo stack. Pending updates: {info.get('pending_update_count')}")
            return
        if info.get("url") not in ("", endpoint):
            raise SetupError("Another webhook is configured. Nothing changed.")
        return register(token, settings["secret"], endpoint, username)
    endpoint = aws("cloudformation", "describe-stacks", "--stack-name", STACK,
                   "--query", "Stacks[0].Outputs[?OutputKey=='TelegramEndpoint'].OutputValue | [0]")
    parsed = urlsplit(endpoint or "")
    if (parsed.scheme != "https" or not parsed.path or parsed.query or parsed.fragment
            or not re.fullmatch(r"[a-z0-9]+\.execute-api\.ap-south-1\.amazonaws\.com", parsed.netloc)):
        raise SetupError("Deploy the Mumbai stack with its TelegramEndpoint output first.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        token = getpass.getpass("BotFather token for the dedicated Blanket Run bot (hidden): ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise SetupError("Invalid BotFather token format.")
    bot = telegram(token, "getMe")
    username = bot.get("username", "")
    if not bot.get("is_bot") or not re.fullmatch(r"[a-zA-Z0-9_]+", username):
        raise SetupError("Telegram did not return a valid bot identity.")
    previous = telegram(token, "getWebhookInfo").get("url")
    if previous and previous != endpoint:
        raise SetupError(f"@{username} already has a different webhook. Use a dedicated bot. Nothing changed.")
    print(f"Connect @{username} to {STACK} in {REGION}. This replaces any saved demo bot configuration.")
    if input("Type the bot username without @ to confirm: ").strip() != username:
        raise SetupError("Cancelled. Nothing changed.")

    secret = secrets.token_urlsafe(32)
    aws("ssm", "put-parameter", "--name", PARAMETER, "--type", "SecureString",
        "--overwrite", "--value", "file:///dev/stdin",
        data=json.dumps({"token": token, "secret": secret}))
    print("Saved encrypted demo bot settings. If registration fails, rerun this script.")
    register(token, secret, endpoint, username)


def register(token, secret, endpoint, username):
    if not telegram(token, "setWebhook", url=endpoint, secret_token=secret,
                    allowed_updates=["message", "callback_query"]):
        raise SetupError("Webhook registration failed.")
    info = telegram(token, "getWebhookInfo")
    if info.get("url") != endpoint or set(info.get("allowed_updates", [])) != {"message", "callback_query"}:
        raise SetupError("Webhook registration could not be confirmed. Retry setup.")
    print(f"Webhook registered for @{username}. Test it in a private chat at https://t.me/{username}.")


if __name__ == "__main__":
    try:
        main()
    except SetupError as error:
        sys.exit(str(error))
    except (KeyboardInterrupt, EOFError):
        sys.exit("Setup interrupted.")
    except Exception:
        sys.exit("Setup failed. Check the terminal, AWS CLI and network. Provider details withheld.")
