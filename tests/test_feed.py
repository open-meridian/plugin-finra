"""Wants of `finra_short_volume`: each wanted record's symbol read through
the master, FINRA's rows for it summed over every facility into two
statistics a trade date, and every record FINRA cannot answer for declined
with why."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from meridian.errors import NotGranted
from meridian.operations import as_decimal
from meridian.plugin.v1 import operations_pb2 as ops
from meridian.suites import Recorder

from finra.api import SyntheticApi

from conftest import (
    AT,
    BOND,
    EVENING,
    NONE,
    SHORT_VOLUME,
    TWO,
    UNLISTED,
    ZZXA,
    ZZXB,
    ZZXC,
    committed,
    feed,
    lake,
    sent,
    want,
)  # fmt: skip

NEW_YORK = ZoneInfo("America/New_York")


def declines(recorder: Recorder) -> dict[str, int]:
    return {s.entity_id: d.reason for d in recorder.on("DeclineWant") for s in d.subjects}


def sums(name: str, day: str) -> tuple[Decimal, Decimal]:
    """FINRA's rows for a day summed over every facility, from the file."""
    rows = [r for r in committed(name) if r["tradeReportDate"] == day]
    assert len(rows) == 3
    short = sum((Decimal(str(r["shortParQuantity"])) for r in rows), Decimal(0))
    total = sum((Decimal(str(r["totalParQuantity"])) for r in rows), Decimal(0))
    return short, total


async def test_a_wanted_record_gets_two_statistics_a_date_summed_over_facilities(
    tmp_path: Path,
) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder)
    await work.on_observations_wanted(want("w-1", [ZZXA], day="2026-12-04"))
    rows = sent(recorder)
    assert [r.meta.row_key for r in rows] == [
        f"{ZZXA}:2026-12-04:short_volume", f"{ZZXA}:2026-12-04:total_volume"
    ]  # fmt: skip
    short, total = sums("ZZXA.json", "2026-12-04")
    assert [as_decimal(r.value.value) for r in rows] == [short, total]
    assert [ops.StatisticKind.Name(r.kind) for r in rows] == [
        "STATISTIC_KIND_SHORT_VOLUME", "STATISTIC_KIND_TOTAL_VOLUME"
    ]  # fmt: skip
    for row in rows:
        assert row.value.unit == ops.VALUE_UNIT_SHARES
        assert row.meta.business_date == "2026-12-04" and row.meta.source.dataset == SHORT_VOLUME
        midnight = datetime(2026, 12, 4, tzinfo=NEW_YORK)
        assert row.meta.valid_from_ns == int(midnight.timestamp()) * 10**9
        assert [s.entity_id for s in row.meta.subjects] == [ZZXA]
        assert row.meta.raw.key.startswith("responses/2026-12/")
    (params,) = recorder.on("RecordStatistics")
    assert params.want_id == "w-1" and declines(recorder) == {}


async def test_a_range_is_one_request_and_every_trade_date_in_it(tmp_path: Path) -> None:
    recorder = lake()
    api = SyntheticApi(lambda: AT)
    work = feed(tmp_path, recorder, api=api)
    start = int(datetime(2026, 11, 30, tzinfo=NEW_YORK).timestamp()) * 10**9
    until = int(datetime(2026, 12, 5, tzinfo=NEW_YORK).timestamp()) * 10**9
    await work.on_observations_wanted(
        want("w-r", [ZZXB], valid_from_ns=start, valid_until_ns=until)
    )
    days = sorted({r.meta.business_date for r in sent(recorder)})
    assert days == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert api.asked == [("ZZXB", "2026-11-30", "2026-12-04")]


async def test_a_class_separator_is_asked_as_finra_writes_it(tmp_path: Path) -> None:
    recorder = lake()
    api = SyntheticApi(lambda: AT)
    work = feed(tmp_path, recorder, api=api)
    await work.on_observations_wanted(want("w-c", [ZZXC], day="2026-12-03"))
    assert api.asked == [("ZZX/C", "2026-12-03", "2026-12-03")]
    short, _ = sums("ZZX-C.json", "2026-12-03")
    assert as_decimal(sent(recorder)[0].value.value) == short


async def test_two_codes_on_one_record_are_declined_and_logged_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder)
    with caplog.at_level(logging.INFO, logger="finra"):
        await work.on_observations_wanted(want("w-2", [TWO], day="2026-12-04"))
    assert declines(recorder) == {TWO: ops.UNANSWERED_REASON_NOT_COVERED}
    said = [r.getMessage() for r in caplog.records if "not covered" in r.getMessage()]
    assert said == [f"want w-2: {TWO} not covered: several symbols ZZXA, ZZXB"]
    assert sent(recorder) == []


async def test_a_fixed_income_record_and_no_record_are_not_covered(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder)
    with caplog.at_level(logging.INFO, logger="finra"):
        await work.on_observations_wanted(want("w-3", [BOND, NONE], day="2026-12-04"))
    assert declines(recorder) == {
        BOND: ops.UNANSWERED_REASON_NOT_COVERED, NONE: ops.UNANSWERED_REASON_NOT_COVERED
    }  # fmt: skip
    said = sorted(r.getMessage() for r in caplog.records if "not covered" in r.getMessage())
    assert said == [
        f"want w-3: {BOND} not covered: not an equity or fund",
        f"want w-3: {NONE} not covered: no record",
    ]


async def test_a_day_older_than_a_year_is_beyond_history(tmp_path: Path) -> None:
    recorder = lake()
    api = SyntheticApi(lambda: AT)
    work = feed(tmp_path, recorder, api=api)
    await work.on_observations_wanted(want("w-old", [ZZXA], day="2025-12-06"))
    assert declines(recorder) == {ZZXA: ops.UNANSWERED_REASON_BEYOND_HISTORY}
    assert api.asked == []


async def test_finras_second_answer_for_a_date_is_the_same_rows_next_version(
    tmp_path: Path,
) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder)
    await work.on_observations_wanted(want("w-a", [ZZXA], day="2026-12-04"))
    await work.on_observations_wanted(want("w-b", [ZZXA], day="2026-12-04"))
    first, second = recorder.on("RecordStatistics")
    keys = [r.meta.row_key for r in first.statistics]
    assert [r.meta.row_key for r in second.statistics] == keys
    versions = recorder.statistic_versions  # type: ignore[attr-defined]
    assert [versions[k][0] for k in keys] == [2, 2]
    assert as_decimal(second.statistics[0].value.value) != as_decimal(
        first.statistics[0].value.value
    )
    # Asked a third time, unchanged: the same raw answer named, no new version.
    await work.on_observations_wanted(want("w-c", [ZZXA], day="2026-12-04"))
    assert [versions[k][0] for k in keys] == [2, 2]


async def test_a_day_finra_answers_nothing_for_is_never_a_zero(tmp_path: Path) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder)
    await work.on_observations_wanted(want("w-s", [UNLISTED, ZZXA], day="2026-11-28"))
    assert declines(recorder) == {
        UNLISTED: ops.UNANSWERED_REASON_SOURCE_SILENT, ZZXA: ops.UNANSWERED_REASON_SOURCE_SILENT
    }  # fmt: skip
    # Today before 18:00 New York: nothing yet, and nothing declined.
    await work.on_observations_wanted(want("w-t", [ZZXA], day="2026-12-07"))
    assert sent(recorder) == [] and len(recorder.on("DeclineWant")) == 1


async def test_without_the_credential_every_record_is_not_entitled(tmp_path: Path) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder, api=None, waiting="finra_client_secret is not set")
    work.use(_Unasked(), "finra_client_secret is not set")
    await work.on_observations_wanted(want("w-k", [ZZXA, ZZXB], day="2026-12-04"))
    assert declines(recorder) == {
        ZZXA: ops.UNANSWERED_REASON_NOT_ENTITLED, ZZXB: ops.UNANSWERED_REASON_NOT_ENTITLED
    }  # fmt: skip


class _Unasked(SyntheticApi):
    """A live API that must not be asked."""

    mode = "live"

    def __init__(self) -> None:
        super().__init__(lambda: AT)

    async def query(self, *_: object) -> list:  # type: ignore[type-arg]
        raise AssertionError("FINRA asked without the credential")


async def test_a_match_is_kept_and_a_miss_asked_again(tmp_path: Path) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder)
    for n in range(2):
        await work.on_observations_wanted(want(f"w-{n}", [ZZXA, NONE], day="2026-12-04"))
    read = [p.instrument_id for p in recorder.on("ResolveInstrument")]
    assert read.count(ZZXA) == 1 and read.count(NONE) == 2


async def test_a_plugin_not_granted_reads_stops_asking(tmp_path: Path) -> None:
    recorder = lake()

    def refused(_: object) -> None:
        raise NotGranted("ResolveInstrument", "not granted")

    recorder.answer("ResolveInstrument", refused)
    work = feed(tmp_path, recorder)
    await work.on_observations_wanted(want("w-g", [ZZXA, ZZXB], day="2026-12-04"))
    assert declines(recorder) == {
        ZZXA: ops.UNANSWERED_REASON_NOT_ENTITLED, ZZXB: ops.UNANSWERED_REASON_NOT_ENTITLED
    }  # fmt: skip
    assert len(recorder.on("ResolveInstrument")) == 1


async def test_a_standing_want_is_kept_current_each_evening(tmp_path: Path) -> None:
    recorder = lake()
    at = [AT]
    api = SyntheticApi(lambda: at[0])
    work = feed(tmp_path, recorder, api=api, now=lambda: at[0])
    await work.on_observations_wanted(want("w-st", [ZZXB], standing=True))
    latest = {r.meta.business_date for r in sent(recorder)}
    assert latest == {"2026-12-04"}  # the latest trade date
    at[0] = EVENING
    await work.keep_current()
    days = sorted({r.meta.business_date for r in sent(recorder)})
    assert len(days) == 10 and days[-1] == "2026-12-04" and days[0] == "2026-11-20"
    assert api.asked[-1] == ("ZZXB", "2026-11-17", "2026-12-07")
    recorder.answer(
        "WantWithdrawn", lambda _: ops.WantWithdrawnEvent(want_id="w-st", dataset=SHORT_VOLUME)
    )
    await recorder.hear(work, "WantWithdrawn")
    asked = len(api.asked)
    await work.keep_current()
    assert len(api.asked) == asked


async def test_the_symbols_tab_says_each_match_and_miss(tmp_path: Path) -> None:
    recorder = lake()
    work = feed(tmp_path, recorder)
    await work.on_observations_wanted(want("w-1", [ZZXA, TWO], day="2026-12-04"))
    held = work.status.symbols
    assert held[ZZXA].symbol == "ZZXA" and held[ZZXA].last_date == "2026-12-04"
    assert held[TWO].symbol == "" and held[TWO].why == "several symbols ZZXA, ZZXB"
