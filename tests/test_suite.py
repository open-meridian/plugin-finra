"""The data suite (meridian.suites), each case FINRA's short volume presents
mapped to the plugin's own work on the answers committed with it: a record
it cannot answer for declined, a standing want withdrawn, its dataset's
licence read.

Short volume is neither a price, a rate, a trade, a quote, an outcome nor a
filing, and the plugin resolves no symbol into a record: each of those
cases is named with why. The cases every suite holds that the SDK answers
(a replacement, the template catalogue, an event group heard) are the SDK's.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path

from meridian.plugin.v1 import operations_pb2 as ops
from meridian.roles.data.testing import RATES_CASES, RATES_NOT_PRESENTED
from meridian.suites import ANSWERED_BY_SDK, Recorder, run

from conftest import BOND, SHORT_VOLUME, feed, lake, want

PRESENTED = ("a-subject-declined", "a-standing-want-withdrawn", "reads-its-datasets-licences")
#: The filings slice's cases: another publisher's.
FILINGS = (
    "a-filing-recorded", "a-fact-restated", "a-fact-confirmed", "a-complete-holdings-report",
    "a-cusip-used-as-key", "a-stake-crossed", "a-dividend-declared", "a-rating-action",
    "resolves-a-filer",
)  # fmt: skip
NOT_PRESENTED = {
    **{c: why for c, why in RATES_NOT_PRESENTED.items() if c not in PRESENTED},
    **{c: "it records short and total volume, never rates" for c in RATES_CASES},
    **{c: "it records short and total volume, never filings" for c in FILINGS},
    "an-asset-that-does-not-resolve": (
        "it answers wants of records the deployment holds and never resolves a symbol"
    ),
    "reports-its-feed-delay": (
        "FINRA states no publication time on a day's figures, so no row carries a source time"
    ),
    "records-a-datasets-liveness": "it asks FINRA when wanted and streams nothing",
    "reads-a-calendar": "its dataset declares no calendar: FINRA's answers name the trade dates",
    "asks-for-a-settlement-date": "a day's volume settles nothing",
    "records-a-derived-series": "FINRA's figures are statistics of a security, not a series",
    "records-a-chains-series": "it records a security's day, never an option chain",
    "records-open-interest": "FINRA publishes short and total volume, never open interest",
    "a-chain-row-is-never-resolved": "it records a security's day, never an option chain",
}


def producers(tmp: Path) -> dict[str, Callable[[Recorder], Awaitable[None]]]:
    async def declined(recorder: Recorder) -> None:
        # A fixed-income record: FINRA's short volume covers stocks and funds.
        work = feed(tmp, lake_of(recorder))
        asked = want("w-2", [BOND], day="2026-12-04").message
        recorder.answer("ObservationsWanted", lambda _: asked)
        await recorder.hear(work, "ObservationsWanted")

    async def withdrawn(recorder: Recorder) -> None:
        work = feed(tmp, lake_of(recorder))
        recorder.answer(
            "WantWithdrawn",
            lambda _: ops.WantWithdrawnEvent(want_id="w-standing", dataset=SHORT_VOLUME),
        )
        await recorder.hear(work, "WantWithdrawn")

    async def licences(recorder: Recorder) -> None:
        recorder.answer(
            "ListDatasets",
            lambda _: ops.ListDatasetsResult(licences=[ops.DatasetLicence(dataset=SHORT_VOLUME)]),
        )
        work = feed(tmp, recorder)
        await work.wants.read_licences()
        assert work.wants.licensed == {SHORT_VOLUME}

    return {
        "a-subject-declined": declined,
        "a-standing-want-withdrawn": withdrawn,
        "reads-its-datasets-licences": licences,
    }


def lake_of(recorder: Recorder) -> Recorder:
    """The suite's recorder, holding the instruments the tests' lake holds."""
    held = lake()
    for row in ("ResolveInstrument", "ResolveIdentifier", "RecordStatistics"):
        recorder.answer(row, held._answers[row])  # noqa: SLF001 - the tests' own stand-in
    return recorder


def test_the_data_suite_passes(tmp_path: Path) -> None:
    report = run("data", producers(tmp_path), not_presented=NOT_PRESENTED, instance_id="finra")
    assert report.passed, report.failures
    assert sorted(report.not_presented) == sorted(NOT_PRESENTED)
    assert sorted(report.passed_cases) == sorted([*PRESENTED, *ANSWERED_BY_SDK])
    assert report.answered_by_sdk == list(ANSWERED_BY_SDK)
