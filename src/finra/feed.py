"""FINRA's Reg SHO daily short-sale volume into the lake: each wanted
record's symbol read through the master, FINRA's rows for it summed over
every facility, and two statistics recorded a trade date.

**Subjects.** The plugin answers wants of the deployment's records; it never
resolves a symbol into a record and never mints. A wanted record is read
with `resolve_instrument`. Its codes are the values of its `ticker` and
`symbol` identifiers, whatever their source, upper-cased, a class separator
`.` or `-` written `/` as FINRA writes it (`BRK/B`). An equity or a fund
with exactly one distinct code is asked as that symbol; any other record is
declined `not_covered`, said once at INFO with why. A match is kept for the
process; a miss is asked again on the next want. A plugin the deployment
does not let read records declines every subject `not_entitled`.

**Rows.** FINRA answers one row per reporting facility per day. The rows of
a day are summed -- `shortParQuantity` (short volume, short-exempt
included) and `totalParQuantity` -- into two `Statistic` rows, kinds
`short_volume` and `total_volume`, in shares, keyed
`<record>:<date>:<kind>`, valid from the day's start in New York, the trade
date their business date. A later FINRA update of a day is the same row
keys' next version. Short-exempt volume and the facilities' split stay in
the raw record.

**Wants.** A business date, a range of time, or the latest trade date. A
day FINRA answers nothing for is never a zero: declined `source_silent` for
a past day; nothing for today before 18:00 New York, when FINRA publishes.
Days before FINRA's rolling year are declined `beyond_history`. A standing
want is kept current once a day at 18:30 New York, the last ten trade days
asked again so FINRA's late updates land as versions. While the credential
is missing every subject is declined `not_entitled`, and FINRA is asked
nothing.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import meridian
from meridian.errors import NotGranted
from meridian.helpers import chains
from meridian.operations import Statistic
from meridian.plugin.v1 import operations_pb2 as ops
from meridian.roles import data

from . import api as finra_api
from .api import DATE_FIELD, Unreachable, Waiting, parse_rows
from .declared import DAY_TIME_ZONE, HISTORY, KEYS, SHORT_VOLUME, STATISTIC
from .raw import RawStore

log = logging.getLogger("finra")

NEW_YORK = ZoneInfo(DAY_TIME_ZONE)
#: The identifier schemes whose values are a record's codes.
CODES = ("ticker", "symbol")
#: The asset classes FINRA's short volume covers.
COVERED = (ops.ASSET_CLASS_EQUITY, ops.ASSET_CLASS_FUND)
#: When FINRA has published a trade date's figures, New York's time.
PUBLISHED = day_time(18, 0)
#: When a standing want is kept current, New York's time.
KEPT_CURRENT_AT = day_time(18, 30)
#: The trade days a standing want asks again each evening, and the calendar
#: days asked to find them.
KEPT_DAYS = 10
KEPT_SPAN = timedelta(days=20)
#: The calendar days a want of the latest asks, to find the latest trade date.
LATEST_SPAN = timedelta(days=14)
#: The row kinds, by FINRA's field summed into each.
KINDS = (("short_volume", "shortParQuantity"), ("total_volume", "totalParQuantity"))
_KIND_VALUES = {
    "short_volume": ops.STATISTIC_KIND_SHORT_VOLUME,
    "total_volume": ops.STATISTIC_KIND_TOTAL_VOLUME,
}
NOT_READ = "its record could not be read (this plugin is not granted instrument reads)"


def _ns(moment: datetime) -> int:
    return int(moment.timestamp() * 1_000_000) * 1000


def finra_code(value: str) -> str:
    """A code as FINRA writes it: upper-cased, a class separator `/`."""
    return value.strip().upper().replace(".", "/").replace("-", "/")


def symbol_in(record: Any) -> tuple[str, str]:
    """The one symbol a record is asked as, or empty with why."""
    if record.asset_class not in COVERED:
        return "", "not an equity or fund"
    codes = sorted(
        {finra_code(i.value) for i in record.identifiers if i.scheme in CODES and i.value.strip()}
    )
    if not codes:
        return "", "no symbol"
    if len(codes) > 1:
        return "", f"several symbols {', '.join(codes)}"
    return codes[0], ""


@dataclass(frozen=True)
class Day:
    """A symbol's trade date as FINRA answered it, summed over facilities."""

    day: date
    short: Decimal
    total: Decimal
    facilities: int
    key: str


def summed(rows: Iterable[tuple[Mapping[str, Any], str]]) -> dict[date, Day]:
    """FINRA's rows, each with the key of the answer holding it, summed by
    trade date over every facility; a row that does not read left out."""
    held: dict[date, list[Any]] = {}
    for row, key in rows:
        try:
            day = date.fromisoformat(str(row.get(DATE_FIELD, ""))[:10])
            short, total = Decimal(row["shortParQuantity"]), Decimal(row["totalParQuantity"])
        except (KeyError, ValueError, ArithmeticError, TypeError):
            continue
        was = held.setdefault(day, [Decimal(0), Decimal(0), 0, key])
        was[0] += short
        was[1] += total
        was[2] += 1
        was[3] = key
    return {d: Day(d, s, t, n, k) for d, (s, t, n, k) in held.items()}


@dataclass
class SymbolState:
    """One wanted record as the Symbols tab lists it."""

    subject: str
    symbol: str = ""
    why: str = ""
    last_date: str = ""


@dataclass
class Status:
    """What the plugin last did, for its pages; held in memory, lost on a
    restart and read again by the first want."""

    mode: str = "live"
    #: Why FINRA is not asked: the settings missing, named; empty once set.
    waiting: str = ""
    started_at: datetime | None = None
    last_call_at: datetime | None = None
    last_status: int = 0
    error: str = ""
    calls: int = 0
    kept_current_at: datetime | None = None
    #: Each wanted record, by its ID.
    symbols: dict[str, SymbolState] = field(default_factory=dict)


class Failed(Exception):  # noqa: N818 - what an answer was
    """FINRA refused or did not answer; its words."""


class Feed(data.Role):
    """The plugin's data role class, its acts made on itself -- registered
    with `meridian.run`, or bound to the suite's `Recorder` in its tests --
    reading records, asking FINRA, recording statistics, answering wants."""

    def __init__(
        self,
        api: finra_api.Api,
        raw: RawStore,
        now: Callable[[], datetime] = finra_api.utc_now,
        waiting: str = "",
    ) -> None:
        self.api = api
        self.raw = raw
        self.now = now
        clock = lambda: _ns(self.now())  # noqa: E731 - one clock for all
        self.wants = data.Wants(self, KEYS, clock_ns=clock)
        self.status = Status(mode=api.mode, waiting=waiting, started_at=now())
        self.reads_instruments = True
        #: Each record matched, by ID, to its symbol: kept for the process.
        self.matched: dict[str, str] = {}
        #: A standing want's records, by ID, with their symbols.
        self.standing: dict[str, str] = {}

    def use(self, api: finra_api.Api, waiting: str) -> None:
        """Ask `api` from now on: the settings changed."""
        self.api = api
        self.status.mode = api.mode
        self.status.waiting = waiting

    @property
    def waiting(self) -> str:
        """Why FINRA is not asked: the credential missing, live; empty where
        it may be asked."""
        return "" if self.api.mode == "synthetic" else self.status.waiting

    # ── Subjects ────────────────────────────────────────────────────────

    async def symbol_of(self, subject: str) -> tuple[str, str]:
        """The symbol a wanted record is asked as, or empty with why."""
        held = self.status.symbols.setdefault(subject, SymbolState(subject))
        if subject in self.matched:
            return self.matched[subject], ""
        if not self.reads_instruments:
            return "", NOT_READ
        try:
            found = await self.resolve_instrument(instrument_id=subject, as_of_ns=_ns(self.now()))
        except NotGranted:
            log.warning("this data plugin may not read an instrument's record")
            self.reads_instruments = False
            held.why = NOT_READ
            return "", NOT_READ
        symbol, why = symbol_in(found.instrument) if found.found else ("", "no record")
        held.symbol, held.why = symbol, why
        if symbol:
            self.matched[subject] = symbol
        return symbol, why

    # ── Asking FINRA ────────────────────────────────────────────────────

    async def days(self, symbol: str, start: date, end: date) -> dict[date, Day]:
        """A symbol's trade dates between two days, summed over facilities,
        each answer kept before it is read; Failed where FINRA refused or did
        not answer."""
        try:
            answers = await self.api.query(symbol, start, end)
        except Unreachable as failed:
            self.status.error = str(failed)
            raise Failed(str(failed)) from failed
        rows: list[tuple[Mapping[str, Any], str]] = []
        for fetched in answers:
            self.status.calls += 1
            self.status.last_call_at = fetched.fetched_at
            self.status.last_status = fetched.status
            key = self.raw.keep(fetched)
            if fetched.status != 200:
                self.status.error = fetched.error
                raise Failed(fetched.error)
            rows.extend((row, key) for row in parse_rows(fetched.body))
        self.status.error = ""
        return summed(rows)

    def rows_of(
        self, subject: str, symbol: str, days: Iterable[Day], kinds: Sequence[int]
    ) -> list[Statistic]:
        """Each day as its two statistics, each naming the answer the day's
        figures were first read from."""
        rows: list[Statistic] = []
        for day in sorted(days, key=lambda d: d.day):
            stamp = day.day.isoformat()
            first = self.raw.first(
                f"{symbol}:{stamp}", stamp[:7], day.key, f"{day.short}|{day.total}"
            )
            raw = self.plugin.raw_record(first)
            for kind, _ in KINDS:
                if kinds and _KIND_VALUES[kind] not in kinds:
                    continue
                value = day.short if kind == "short_volume" else day.total
                rows.append(
                    chains.statistic(
                        subject,
                        (),
                        kind,
                        value,
                        day.day,
                        dataset=self.wants.dataset(SHORT_VOLUME),
                        unit="shares",
                        raw=raw,
                    )  # fmt: skip
                )
        self.raw.save_firsts()
        held = self.status.symbols.setdefault(subject, SymbolState(subject, symbol))
        latest = max((d.day.isoformat() for d in days), default="")
        held.last_date = max(held.last_date, latest)
        return rows

    # ── Wants ───────────────────────────────────────────────────────────

    async def on_observations_wanted(
        self, heard: meridian.Heard[ops.ObservationsWantedEvent]
    ) -> None:
        """Record what the lake wants of `finra_short_volume`, or decline it
        (the SDK's `Wants.hear`, answered by `answer`)."""
        await self.wants.hear(heard, self.answer)

    async def on_want_withdrawn(self, heard: meridian.Heard[ops.WantWithdrawnEvent]) -> None:
        """A standing want withdrawn: its records no longer kept current for it."""
        held = self.wants.withdraw(heard.message.want_id)
        if held is not None:
            still = {s for w in self.wants.standing.values() for s in w.subjects}
            for subject in held.subjects:
                if subject not in still:
                    self.standing.pop(subject, None)
        log.info("standing want %s withdrawn", heard.message.want_id)

    def today(self) -> date:
        return self.now().astimezone(NEW_YORK).date()

    def published_today(self) -> bool:
        return self.now().astimezone(NEW_YORK).time() >= PUBLISHED

    def _window(self, want: ops.ObservationsWantedEvent) -> tuple[date, date] | None:
        """The days a want asks for, New York's; None for the latest."""
        if want.business_date:
            day = date.fromisoformat(want.business_date)
            return day, day
        if want.valid_from_ns or want.valid_until_ns:
            start = datetime.fromtimestamp(want.valid_from_ns // 10**9, NEW_YORK).date()
            until = want.valid_until_ns - 1 if want.valid_until_ns else _ns(self.now())
            return start, datetime.fromtimestamp(until // 10**9, NEW_YORK).date()
        return None

    async def answer(
        self,
        want: ops.ObservationsWantedEvent,
        key: str,
        subjects: list[str],
        kinds: tuple[int, ...],
    ) -> dict[str, str]:
        """One want answered from FINRA: its statistics recorded against it,
        and each record declined, with why."""
        ours = set(_KIND_VALUES.values())
        if (
            key not in KEYS
            or want.data_type not in ("", STATISTIC)
            or (kinds and not ours & set(kinds))
        ):
            return {s: "not_covered" for s in subjects}
        if self.waiting:
            return {s: "not_entitled" for s in subjects}
        declined: dict[str, str] = {}
        for subject in subjects:
            symbol, why = await self.symbol_of(subject)
            if not symbol and why == NOT_READ:
                declined[subject] = "not_entitled"
                continue
            if not symbol:
                declined[subject] = "not_covered"
                log.info("want %s: %s not covered: %s", want.want_id, subject, why)
                continue
            reason = await self._record(want, subject, symbol, kinds)
            if reason:
                declined[subject] = reason
            if want.standing and reason != "beyond_history":
                self.wants.stand(want, [subject], kinds)
                self.standing[subject] = symbol
        return declined

    async def _record(
        self, want: ops.ObservationsWantedEvent, subject: str, symbol: str, kinds: Sequence[int]
    ) -> str:
        """Record the days a want asks of one record; the reason it is
        declined, or empty where a day was recorded or none is due yet."""
        today = self.today()
        oldest = today - timedelta(days=HISTORY)
        window = self._window(want)
        start, end = window if window is not None else (today - LATEST_SPAN, today)
        if end < oldest:
            return "beyond_history"
        start, end = max(start, oldest), min(end, today)
        if start > end:
            return ""  # every day asked is still to come
        try:
            found = await self.days(symbol, start, end)
        except Waiting:
            return "not_entitled"
        except Failed as failed:
            log.warning("want %s: %s not read: %s", want.want_id, symbol, failed)
            return "source_silent"
        if window is None and found:
            found = {max(found): found[max(found)]}
        if not found:
            due = end < today or self.published_today()
            return "source_silent" if due or start < today else ""
        rows = self.rows_of(subject, symbol, found.values(), kinds)
        await self.wants.record("statistics", rows, SHORT_VOLUME, want.want_id)
        return ""

    # ── Keeping standing wants current ──────────────────────────────────

    async def keep_current(self) -> int:
        """Each standing want's records asked again for their last ten trade
        days, so FINRA's late updates land as versions; how many rows were
        sent."""
        self.status.kept_current_at = self.now()
        if self.waiting or not self.standing:
            return 0
        today = self.today()
        sent = 0
        for subject, symbol in list(self.standing.items()):
            try:
                found = await self.days(symbol, today - KEPT_SPAN, today)
            except (Failed, Waiting) as failed:
                log.warning("%s (%s) not kept current: %s", subject, symbol, failed)
                continue
            recent = sorted(found)[-KEPT_DAYS:]
            rows = self.rows_of(subject, symbol, (found[d] for d in recent), ())
            if rows:
                sent += await self.wants.record("statistics", rows, SHORT_VOLUME)
        return sent

    def next_keep_current(self) -> datetime:
        """The next 18:30 New York on a weekday, in UTC."""
        local = self.now().astimezone(NEW_YORK)
        at = datetime.combine(local.date(), KEPT_CURRENT_AT, tzinfo=NEW_YORK)
        while at <= local or at.weekday() >= 5:
            at = datetime.combine(at.date() + timedelta(days=1), KEPT_CURRENT_AT, tzinfo=NEW_YORK)
        return at.astimezone(UTC)
