"""FINRA's Query API, and its stand-in.

Two kinds of request are made, and nothing else:

- `POST https://ews.fip.finra.org/fip/rest/ews/oauth2/access_token?grant_type=client_credentials`
  -- a token, asked with the deployment's FINRA API client ID and secret as
  Basic authentication. It is kept until 60 seconds before the `expires_in`
  FINRA gives it, and never logged, kept with an answer or shown;
- `POST https://api.finra.org/data/group/otcMarket/name/regShoDaily` -- one
  symbol's Reg SHO daily short-sale volume over a range of trade dates, as
  JSON, sent `Authorization: Bearer <token>`. FINRA answers one row per
  reporting facility per day. The body filters by the symbol and the dates
  and never sorts: FINRA refuses a sort unless every partition key is an
  equality filter. An answer past FINRA's limit of 5,000 rows is paged by
  `offset`, as its `record-total` header says.

A data call refused 401 fetches one new token and is asked once more.

**Nothing without the credential.** While the client ID or the secret is
missing, `query` raises `Waiting` and asks FINRA nothing.

**Quantities are decimals.** FINRA states fractional shares
(`4454408.868847`): an answer is read with every number a `Decimal`
(`parse_rows`), never a float.

**How fast.** Every request waits for its slot (limits.py).

`SyntheticApi` answers from the answers committed under responses/
(responses/index.json): three fictitious symbols over twenty trade days in
FINRA's layout, one day of one symbol answered anew from its second request
on, so the tests and sample data run offline and the same on any day.
"""

from __future__ import annotations

import asyncio
import base64
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from importlib import resources
from typing import Any, Protocol

from .limits import Limiter, retry_after

DATA_URL = "https://api.finra.org/data/group/otcMarket/name/regShoDaily"
TOKEN_URL = "https://ews.fip.finra.org/fip/rest/ews/oauth2/access_token"
SYMBOL_FIELD = "securitiesInformationProcessorSymbolIdentifier"
DATE_FIELD = "tradeReportDate"
#: The most rows FINRA answers in one request.
LIMIT = 5000
#: A token is renewed this long before FINRA says it expires.
TOKEN_MARGIN = timedelta(seconds=60)
TIMEOUT = 60.0
#: The most of an answer read: a year of one symbol is about 1,000 rows.
MOST_BYTES = 16 * 1024 * 1024
#: The most pages one query reads.
MOST_PAGES = 20

#: How a request is sent: its URL, headers and body to FINRA's status,
#: headers (lower-cased) and body.
Send = Callable[[str, dict[str, str], bytes], tuple[int, dict[str, str], bytes]]


class Unreachable(Exception):  # noqa: N818 - what FINRA was
    """FINRA could not be asked: no answer, or not in time."""


class Waiting(Exception):  # noqa: N818 - what the plugin is
    """The credential is missing: FINRA is asked nothing."""


def query_body(symbol: str, start: date, end: date, offset: int = 0) -> dict[str, Any]:
    """The body of one data request: a symbol's rows between two trade dates."""
    body: dict[str, Any] = {
        "compareFilters": [
            {"compareType": "EQUAL", "fieldName": SYMBOL_FIELD, "fieldValue": symbol}
        ],
        "dateRangeFilters": [
            {"fieldName": DATE_FIELD, "startDate": start.isoformat(), "endDate": end.isoformat()}
        ],
        "limit": LIMIT,
    }
    if offset:
        body["offset"] = offset
    return body


def parse_rows(body: bytes) -> list[dict[str, Any]]:
    """An answer's rows, every number a Decimal; empty where it holds none."""
    try:
        read = json.loads(body or b"[]", parse_float=Decimal, parse_int=Decimal)
    except ValueError:
        return []
    return [r for r in read if isinstance(r, dict)] if isinstance(read, list) else []


@dataclass(frozen=True)
class Fetched:
    """One answer of FINRA's, as received, with what was asked."""

    url: str
    status: int
    body: bytes
    fetched_at: datetime
    symbol: str = ""
    start: str = ""
    end: str = ""
    offset: int = 0
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    @property
    def total(self) -> int:
        said = self.headers.get("record-total", "")
        return int(said) if said.isdigit() else 0

    @property
    def error(self) -> str:
        if self.status == 401:
            return f"{self.url} answered 401: FINRA refused the credential; check it in Settings"
        if self.status == 403:
            return f"{self.url} answered 403: this credential may not read this dataset"
        if self.status == 429:
            return f"{self.url} answered 429: too many requests; paused"
        return f"{self.url} answered {self.status}"


class Api(Protocol):
    mode: str
    limiter: Limiter

    async def query(self, symbol: str, start: date, end: date) -> list[Fetched]: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


def _send(url: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310 - FINRA's https addresses
            read = answer.read(MOST_BYTES + 1)
            status = answer.status
            held = {k.lower(): v for k, v in answer.headers.items()}
    except urllib.error.HTTPError as refused:
        read = refused.read(MOST_BYTES + 1) if refused.fp else b""
        status = refused.code
        held = {k.lower(): v for k, v in (refused.headers or {}).items()}
    except (urllib.error.URLError, TimeoutError, OSError) as failed:
        reason = getattr(failed, "reason", failed)
        raise Unreachable(f"{url.split('?')[0]}: {type(reason).__name__}") from failed
    if len(read) > MOST_BYTES:
        raise Unreachable(f"{url}: answered more than {MOST_BYTES} bytes")
    return status, held, read


class LiveApi:
    """FINRA itself, asked with the deployment's credential, paced by
    `limiter`; `send` is the transport, the network's unless a test gives
    its own."""

    mode = "live"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        limiter: Limiter,
        now: Callable[[], datetime] = utc_now,
        send: Send = _send,
    ) -> None:
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        self.limiter = limiter
        self._now = now
        self._send = send
        self._token = ""
        self._renew_at: datetime | None = None
        #: Tokens fetched, and the last token answer's status, for the page.
        self.tokens = 0
        self.token_status = 0

    @property
    def has_token(self) -> bool:
        """Whether a token is held now: said on the page, its value never."""
        return bool(self._token) and self._renew_at is not None and self._now() < self._renew_at

    async def _ask(
        self, url: str, headers: dict[str, str], body: bytes
    ) -> tuple[int, dict[str, str], bytes]:
        await self.limiter.wait()
        status, held, read = await asyncio.to_thread(self._send, url, headers, body)
        self.limiter.answered(status, retry_after(held.get("retry-after")))
        return status, held, read

    async def token(self, renew: bool = False) -> str:
        """A token, fetched where none is held, it is about to expire, or
        FINRA refused the last; empty where FINRA gave none."""
        if not renew and self.has_token:
            return self._token
        if not (self._client_id and self._client_secret):
            raise Waiting("the FINRA credential is not set")
        basic = base64.b64encode(f"{self._client_id}:{self._client_secret}".encode()).decode()
        status, _, read = await self._ask(
            f"{TOKEN_URL}?grant_type=client_credentials",
            {"Authorization": f"Basic {basic}", "Accept": "application/json"},
            b"",
        )
        self.tokens += 1
        self.token_status = status
        self._token, self._renew_at = "", None
        try:
            answer = json.loads(read) if status == 200 else {}
        except ValueError:
            answer = {}
        if isinstance(answer, dict) and isinstance(answer.get("access_token"), str):
            lasts = str(answer.get("expires_in", "0"))
            seconds = int(lasts) if lasts.isdigit() else 0
            self._token = answer["access_token"]
            self._renew_at = self._now() + timedelta(seconds=seconds) - TOKEN_MARGIN
        return self._token

    async def query(self, symbol: str, start: date, end: date) -> list[Fetched]:
        """A symbol's rows between two trade dates: each page FINRA answered,
        the last refused where one was."""
        if not (self._client_id and self._client_secret):
            raise Waiting("the FINRA credential is not set")
        answers: list[Fetched] = []
        offset = 0
        for _ in range(MOST_PAGES):
            got = await self._page(symbol, start, end, offset)
            answers.append(got)
            offset += len(parse_rows(got.body))
            if got.status != 200 or offset >= got.total or not got.body.strip(b"[] \n"):
                break
        return answers

    async def _page(self, symbol: str, start: date, end: date, offset: int) -> Fetched:
        body = json.dumps(query_body(symbol, start, end, offset)).encode()
        for renew in (False, True):
            token = await self.token(renew)
            status, held, read = await self._ask(
                DATA_URL,
                {
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },  # fmt: skip
                body,
            )
            if status != 401:
                break
        return Fetched(
            DATA_URL, status, read, self._now(), symbol, start.isoformat(), end.isoformat(),
            offset, held,
        )  # fmt: skip


class SyntheticApi:
    """The answers committed under responses/: each symbol's rows between the
    dates asked, its update served from its second request on; any other
    symbol answers no rows, as FINRA answers one it holds nothing for."""

    mode = "synthetic"

    def __init__(self, now: Callable[[], datetime] = utc_now) -> None:
        self._now = now
        self.limiter = Limiter()
        held = resources.files(__package__).joinpath("responses")
        index = json.loads(held.joinpath("index.json").read_text(encoding="utf-8"))

        def read(name: str) -> list[dict[str, Any]]:
            # Read as written: a number dumped again keeps its digits, and is
            # read as a Decimal from the answer's text (parse_rows).
            rows = json.loads(held.joinpath(name).read_text(encoding="utf-8"))
            return [r for r in rows if isinstance(r, dict)]

        self.answers = {symbol: read(name) for symbol, name in index["answers"].items()}
        self.updates = {symbol: read(name) for symbol, name in index["updates"].items()}
        self.token_answer: dict[str, Any] = json.loads(
            held.joinpath(index["token"]).read_text(encoding="utf-8")
        )
        #: What was asked, as (symbol, from, to).
        self.asked: list[tuple[str, str, str]] = []
        self.tokens = 0
        self.token_status = 0
        self.has_token = False

    async def query(self, symbol: str, start: date, end: date) -> list[Fetched]:
        self.asked.append((symbol, start.isoformat(), end.isoformat()))
        rows = list(self.answers.get(symbol, []))
        if sum(1 for s, _, _ in self.asked if s == symbol) > 1:
            later = {(r[DATE_FIELD], r["marketCode"]): r for r in self.updates.get(symbol, [])}
            rows = [later.get((r[DATE_FIELD], r["marketCode"]), r) for r in rows]
        first, last = start.isoformat(), end.isoformat()
        chosen = [r for r in rows if first <= str(r.get(DATE_FIELD, "")) <= last]
        body = json.dumps(chosen).encode()
        return [
            Fetched(
                DATA_URL,
                200,
                body,
                self._now(),
                symbol,
                first,
                last,
                0,
                {"record-total": str(len(chosen)), "record-offset": "0"},
            )  # fmt: skip
        ]


def api(
    synthetic: bool,
    client_id: str,
    client_secret: str,
    limiter: Limiter,
    now: Callable[[], datetime] = utc_now,
) -> Api:
    return SyntheticApi(now) if synthetic else LiveApi(client_id, client_secret, limiter, now)
