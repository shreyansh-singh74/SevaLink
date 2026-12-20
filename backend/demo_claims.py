"""Run the ten-volunteer demonstration against an approved simulated plan."""

import argparse
from collections import Counter

from test_local import call, race_claims


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="Local rehearsal base URL")
    base = parser.parse_args().base.rstrip("/")
    status, health = call(base, "/health")
    if status != 200 or health.get("dataOrigin") != "SIMULATED":
        raise SystemExit("Use a simulated Blanket Run endpoint.")
    if health.get("mode") == "aws":
        raise SystemExit("AWS claims require a linked Telegram volunteer. Use the local rehearsal server.")
    rows = call(base, "/assignments")[1]["assignments"]
    matches = [row for row in rows if row["status"] == "OPEN"
               and row["shelterRequestId"] == "sh-north-critical-demo" and row["quantity"] == 80]
    if len(matches) != 1:
        raise SystemExit("Approve a fresh demo plan first. Expected one open 80-blanket pickup.")
    pickup_id = matches[0]["id"]
    print(f'{health["mode"].upper()} · Simulated North A · 80 blankets · {pickup_id}', flush=True)
    results = race_claims(base, pickup_id)
    counts = Counter(status for status, _ in results)
    print(f'10 claim attempts · {counts[200]} accepted · {counts[409]} conflicts · '
          f'{10-counts[200]-counts[409]} other responses')
    final = next(row for row in call(base, "/assignments")[1]["assignments"] if row["id"] == pickup_id)
    print(f'Stored pickup · {final["status"]} · {final.get("volunteerName", "unassigned")}')
    if counts != {200: 1, 409: 9} or final["status"] != "CLAIMED" or (200, final) not in results:
        raise SystemExit("Unexpected result. Review the assignment before continuing.")


if __name__ == "__main__":
    main()
