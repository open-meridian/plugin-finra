"""The plugin's pages, under Manage alone: the data role's common pages,
Connection and Datasets, each also a read tool for agents on the
deployment's MCP under the role's names (`read_connection`,
`read_datasets`). Each record is the role's (`meridian.roles.data`),
extended with FINRA's fields; each template is the role's, with FINRA's
nuance at its blocks or, for the Datasets tabs, its sections in its order.

A data plugin shows its connectivity, its datasets and how its subjects
resolve, and no data:

- **Connection** (`/`): "Key" -- the mode (Live, Sample data, or No key
  while the credential is missing), whether the client ID and secret are
  set (named, their values never shown), and **FINRA**: whether a token is
  held ("set" or "not set", never the token), the last call, its status and
  the last error; "Limits and use" -- FINRA's limit and the pace kept;
  "Stream": it does not stream.
- **Datasets** (`/datasets`): the role's sections and FINRA's as tabs, one
  shown at a time (`?view=`): "Served" (with "Subjects" under it), "Wants",
  **Symbols** (each wanted record, the symbol it is asked as or why none,
  and the last trade date recorded, searched) and **Terms**.

Neither shows a figure. Settings change through core's tools; the pages
hold no actions.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import meridian
from meridian.roles import data

from . import records
from .api import DATA_URL
from .declared import CATALOGUE, TERMS
from .feed import Feed, Status
from .limits import FINRA_MOST_PER_MINUTE

TITLE = "FINRA"
#: The kit these pages are built on.
KIT = "0.13.0"

pages = meridian.Pages(TITLE, templates=Path(__file__).parent / "templates", kit=KIT)

CONNECTION = "/"
DATASETS = "/datasets"

#: The longest search the Symbols tab reads.
MOST_QUERY = 100
#: The Datasets page's tabs, one shown at a time (`?view=`), the first by default.
VIEWS = ("served", "wants", "symbols", "terms")
#: How many wants the Datasets tab lists; read_datasets answers every one held.
SHOWN_WANTS = 3
#: What FINRA's short volume covers, said where entitled.
COVERED = "Reg SHO daily short-sale volume for every listed stock and fund"

_held: dict[str, Feed] = {}


def hold(feed: Feed) -> None:
    """The feed the pages read, once the plugin has registered."""
    _held["feed"] = feed


def _status() -> tuple[Status, Feed | None]:
    feed = _held.get("feed")
    waiting = "finra_client_id and finra_client_secret are not set"
    return (feed.status if feed is not None else Status(waiting=waiting), feed)


def _iso(moment: datetime | None) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds") if moment else ""


def _waiting(status: Status) -> str:
    return "" if status.mode == "synthetic" else status.waiting


def _mode(status: Status) -> str:
    if status.mode == "synthetic":
        return "Sample data"
    return "No key" if status.waiting else "Live"


def _state(status: Status, feed: Feed | None) -> tuple[str, str, str]:
    """The head's status: its state, what it means, and its detail."""
    waiting = _waiting(status)
    if waiting:
        return "warn", "Waiting for the FINRA credential", waiting
    if status.error and status.last_status in (0, 401, 403):
        return "error", "Not answering", status.error
    if status.error:
        return "warn", "Answering", status.error
    if status.last_call_at is None:
        return "ok", "Sample data" if status.mode == "synthetic" else "Ready", "Asked when wanted"
    unmatched = sorted(s.subject for s in status.symbols.values() if not s.symbol)
    if unmatched:
        plural = "record" if len(unmatched) == 1 else "records"
        return "warn", f"{len(unmatched)} wanted {plural} not covered", ", ".join(unmatched)
    return "ok", "Sample data" if status.mode == "synthetic" else "Answering", ""


def _token(feed: Feed | None) -> str:
    return "set" if feed is not None and getattr(feed.api, "has_token", False) else "not set"


def connection_read(status: Status, feed: Feed | None) -> records.ConnectionRead:
    state, said, _ = _state(status, feed)
    kept = feed.raw.keys() if feed is not None else []
    window = ""
    if feed is not None and feed.raw.granted:
        window = "in the storage the deployment grants, as its responses settings say"
    elif feed is not None:
        window = "in a directory of the plugin's own: this deployment grants no storage"
    waiting = _waiting(status)
    missing = status.waiting if status.mode != "synthetic" else ""
    rate = feed.api.limiter.rate if feed is not None else 0
    return records.ConnectionRead(
        mode=_mode(status),
        credentials=[
            data.Credential("FINRA API client ID", "finra_client_id" not in missing),
            data.Credential("FINRA API client secret", "finra_client_secret" not in missing),
        ],
        entitled_at_vendor="" if waiting else COVERED,
        limit=(
            f"FINRA's {FINRA_MOST_PER_MINUTE:,} requests a minute for one address; this plugin "
            f"asks one at a time, at most {rate} a second, and pauses after a 429"
        ),
        calls=status.calls,
        rate_limited=feed.api.limiter.refused if feed is not None else 0,
        last_call_at=_iso(status.last_call_at),
        last_error=status.error,
        sessions=None,
        state=state,
        said=said,
        source=(
            "The answers committed with the plugin"
            if status.mode == "synthetic"
            else f"{DATA_URL}, one symbol's trade dates a request"
        ),
        waiting=waiting,
        token=_token(feed),
        last_status=status.last_status,
        per_second=rate,
        kept_current=len(feed.standing) if feed is not None else 0,
        kept_current_at=_iso(status.kept_current_at),
        responses_kept=len(kept),
        kept_for=window,
    )


def datasets_read(status: Status, feed: Feed | None) -> records.DatasetsRead:
    instance = feed.plugin.identity.instance_id if feed is not None else "finra"
    waiting = _waiting(status)
    entitled = f"No: {waiting}" if waiting else f"Yes: {COVERED}"
    standing = feed.standing if feed is not None else {}
    return records.DatasetsRead(
        served=data.served(CATALOGUE, instance, feed.wants if feed is not None else None, entitled),
        wants=list(data.want_rows(feed.wants)) if feed is not None else [],
        reads_instruments=feed.reads_instruments if feed is not None else True,
        terms=TERMS,
        symbols=[
            records.SymbolRead(s.subject, s.symbol, s.why, s.last_date, s.subject in standing)
            for _, s in sorted(status.symbols.items())
        ],
    )


def figures(status: Status, feed: Feed | None) -> list[meridian.Figure]:
    """The data role's figures, in its order (`meridian.roles.data`)."""
    state, said, why = _state(status, feed)
    if status.mode == "synthetic" and state == "ok":
        connection: Any = "Sample data"
    elif _waiting(status) or said == "Not answering":
        connection = meridian.Figure(
            "", said, state="error" if state == "error" else "warn", why=why[:200]
        )
    else:
        connection = meridian.Figure(
            "", "Answering", state="warn" if status.error else None, why=status.error[:200]
        )
    last = feed.wants.counts.last_ns if feed is not None else 0
    rate = feed.api.limiter.rate if feed is not None else 0
    return data.figures(
        connection=connection,
        entitled_at_vendor=(
            f"0 of 1 datasets: {_waiting(status)}" if _waiting(status) else "1 of 1 datasets"
        ),
        stream="Does not stream",
        last_recorded=(datetime.fromtimestamp(last / 10**9, UTC) if last else None),
        rate_use=f"at most {rate} a second",
    )


def _moment(value: str) -> str:
    """An ISO moment as a person reads it, to the minute in UTC."""
    if not value:
        return ""
    if len(value) == 10:
        return value
    return datetime.fromisoformat(value).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _weekday(value: str) -> str:
    return date.fromisoformat(value).strftime("%a %d %b %Y") if value else ""


def matching(query: str, *texts: str) -> bool:
    """Whether every word of a search is in one of `texts`, case aside."""
    words = query.lower().split()
    held = " ".join(texts).lower()
    return all(word in held for word in words)


pages.environment.filters["moment"] = _moment
pages.environment.filters["day"] = _weekday


@pages.page(
    CONNECTION,
    "Connection",
    levels="admin",
    answers=records.ConnectionRead,
    name="read_connection",
    description=(
        "How this plugin reaches FINRA's Query API, as every data plugin's Connection answers "
        "it: the mode (Live, Sample data, or No key while finra_client_id or "
        "finra_client_secret is missing, naming it), whether each is set (never a value), what "
        "FINRA serves, FINRA's limit and the pace kept, the requests made and FINRA's "
        "refusals, the last call and why it failed if it did; it does not stream. Then "
        "FINRA's own: whether a token is held (set or not set, never the token), the last "
        "status FINRA answered, how many records are kept current and when, and how many "
        "answers are kept. No figure."
    ),
)
async def connection(request: meridian.Request) -> meridian.Response:
    status, feed = _status()
    read = connection_read(status, feed)
    return pages.answer("connection.html", read, detail=_state(status, feed)[2])


@pages.page(
    DATASETS,
    "Datasets",
    levels="admin",
    answers=records.DatasetsRead,
    name="read_datasets",
    description=(
        "What this plugin serves the lake, as every data plugin's Datasets answers it: "
        "finra_short_volume as the catalogue declares it (each listed stock's and fund's daily "
        "short and total volume, pulled when wanted; New York's day; no calendar), whether a "
        "deployment admin has licensed it, what it recorded and declined; the standing wants "
        "it keeps current and the wants it answered. Then FINRA's own: FINRA's terms in words, "
        "and each wanted record with the symbol it is asked as or why none, and the last trade "
        "date recorded. No figure."
    ),
)
async def datasets(request: meridian.Request) -> meridian.Response:
    status, feed = _status()
    read = datasets_read(status, feed)
    # A browser's search narrows the symbols drawn, and it is drawn the latest
    # wants; a tool answers them all.
    query = request.query.get("q", "").strip()[:MOST_QUERY]
    asked = request.query.get("view", "")
    view = "symbols" if query else asked if asked in VIEWS else VIEWS[0]
    shown = [s for s in read.symbols if matching(query, s.subject, s.symbol, s.why)]
    drawn = read if request.tool_name else replace(read, wants=read.wants[:SHOWN_WANTS])
    return pages.answer(
        "datasets.html",
        drawn,
        query=query,
        view=view,
        shown=shown,
        state=_state(status, feed),
        checked_at=_iso(status.last_call_at),
        wants=len(read.wants),
    )
