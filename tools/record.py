"""Record real FINRA answers to replace or add to the committed ones.

Run by hand, on a machine that reaches FINRA, never in CI:

    python tools/record.py 2026-11-06 2026-12-04 AAPL BRK/B

with the trade dates to record and the symbols. It asks for your own FINRA
API client ID and secret at the prompt, so neither is in your shell history. It writes
each symbol's rows to src/finra/responses/, one request a second, and prints
the lines to add to responses/index.json's "answers". It never writes the
credential or the token. Read what it wrote before committing: the tests
assert on the committed symbols' figures, so a new recording means new
expectations.
"""

from __future__ import annotations

import base64
import getpass
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

DATA_URL = "https://api.finra.org/data/group/otcMarket/name/regShoDaily"
TOKEN_URL = "https://ews.fip.finra.org/fip/rest/ews/oauth2/access_token"
OUT = Path(__file__).resolve().parent.parent / "src" / "finra" / "responses"


def post(url: str, headers: dict[str, str], body: bytes) -> object:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310 - FINRA's https addresses
        read = answer.read()
    time.sleep(1.0)
    return json.loads(read)


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    client_id = input("FINRA API client ID: ").strip()
    secret = getpass.getpass("FINRA API client secret: ").strip()
    if not (client_id and secret):
        print(__doc__, file=sys.stderr)
        return 2
    start, end, symbols = argv[0], argv[1], argv[2:]
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    token = post(
        f"{TOKEN_URL}?grant_type=client_credentials", {"Authorization": f"Basic {basic}"}, b""
    )
    assert isinstance(token, dict)
    bearer = {
        "Authorization": f"Bearer {token['access_token']}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    answers: dict[str, str] = {}
    for symbol in symbols:
        body = {
            "compareFilters": [{
                "compareType": "EQUAL",
                "fieldName": "securitiesInformationProcessorSymbolIdentifier",
                "fieldValue": symbol,
            }],
            "dateRangeFilters": [
                {"fieldName": "tradeReportDate", "startDate": start, "endDate": end}
            ],
            "limit": 5000,
        }  # fmt: skip
        rows = post(DATA_URL, bearer, json.dumps(body).encode())
        name = re.sub(r"[^A-Za-z0-9-]", "-", symbol) + ".json"
        (OUT / name).write_text(json.dumps(rows, indent=1) + "\n")
        answers[symbol] = name
    print(json.dumps(answers, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
