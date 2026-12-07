"""Shared stand-ins: FINRA's answers committed with the plugin, a fixed clock,
the deployment's instrument records, and the lake as the sidecar answers it."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from meridian.plugin.v1 import operations_pb2 as ops
from meridian.receive import Heard
from meridian.roles.data.testing import Lake
from meridian.suites import Recorder

from finra.api import SyntheticApi
from finra.feed import Feed
from finra.raw import RawStore

#: 15:00 UTC on Monday 7 December 2026, 10:00 in New York: before FINRA
#: publishes the day's figures.
AT = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
#: 23:45 UTC the same day, 18:45 in New York: after.
EVENING = datetime(2026, 12, 7, 23, 45, tzinfo=UTC)
INSTANCE = "finra"
SHORT_VOLUME = f"{INSTANCE}:finra_short_volume"
STATISTIC = "meridian.v1.Statistic"

EQUITY = ops.ASSET_CLASS_EQUITY
#: The deployment's records the tests hold: each by its identifiers.
ZZXA = "INS-ZZXA"  # symbol ZZXA@alpaca, an equity
ZZXB = "INS-ZZXB"  # ticker ZZXB, a fund
ZZXC = "INS-ZZXC"  # symbol ZZX.C, asked as ZZX/C
TWO = "INS-TWO"  # two different codes
BOND = "INS-BOND"  # a fixed-income record
NONE = "INS-NONE"  # no record at all
UNLISTED = "INS-QQQQ"  # an equity FINRA answers nothing for


def _id(scheme: str, value: str, source: str) -> ops.Identifier:
    return ops.Identifier(scheme=scheme, value=value, source=source)


def lake() -> Lake:
    """The lake as a test stands it in: the instruments held, and a batch of
    statistics answered as the lake answers any row -- a row key new
    recorded, the same values again unchanged, a changed one its next
    version (`versions` holds each key's)."""
    recorder = Lake(INSTANCE)
    held = recorder.instruments
    held.hold(ZZXA, _id("symbol", "ZZXA", "alpaca"), asset_class=EQUITY)
    held.hold(ZZXB, _id("ticker", "zzxb", "tiingo"), asset_class=ops.ASSET_CLASS_FUND)
    held.hold(ZZXC, _id("symbol", "ZZX.C", "alpaca"), _id("ticker", "ZZX-C", "tiingo"),
              asset_class=EQUITY)  # fmt: skip
    held.hold(TWO, _id("ticker", "ZZXA", "tiingo"), _id("symbol", "ZZXB", "alpaca"),
              asset_class=EQUITY)  # fmt: skip
    held.hold(BOND, _id("symbol", "ZZXA", "alpaca"), asset_class=ops.ASSET_CLASS_DEBT)
    held.hold(UNLISTED, _id("symbol", "QQQQ", "alpaca"), asset_class=EQUITY)
    versions: dict[str, tuple[int, tuple[Any, ...]]] = {}

    def recorded(params: ops.RecordStatisticsParams) -> ops.RecordStatisticsResult:
        done = ops.RecordStatisticsResult()
        for row in params.statistics:
            stated = (row.kind, row.value.value, row.value.unit, row.meta.raw.key)
            was = versions.get(row.meta.row_key)
            if was is None:
                versions[row.meta.row_key] = (1, stated)
                done.recorded += 1
            elif was[1] == stated:
                done.unchanged += 1
            else:
                versions[row.meta.row_key] = (was[0] + 1, stated)
                done.restated += 1
        return done

    recorder.answer("RecordStatistics", recorded)
    recorder.statistic_versions = versions  # type: ignore[attr-defined]
    return recorder


def sent(recorder: Recorder) -> list[ops.Statistic]:
    """Every statistic sent, in the order sent."""
    return [s for params in recorder.on("RecordStatistics") for s in params.statistics]


def feed(
    tmp: Path,
    recorder: Recorder | None = None,
    *,
    api: Any = None,
    at: datetime = AT,
    now: Callable[[], datetime] | None = None,
    waiting: str = "",
) -> Feed:
    """The plugin's work on the lake and FINRA's committed answers, at `at`:
    its data role class bound to the lake."""
    held = recorder if recorder is not None else lake()
    clock: Callable[[], datetime] = now or (lambda: at)
    return held.bind(Feed(api or SyntheticApi(clock), RawStore(tmp), now=clock, waiting=waiting))


def want(
    want_id: str,
    subjects: list[str],
    *,
    day: str = "",
    standing: bool = False,
    dataset: str = SHORT_VOLUME,
    data_type: str = STATISTIC,
    valid_from_ns: int = 0,
    valid_until_ns: int = 0,
) -> Heard:  # type: ignore[type-arg]
    return Heard(
        row="ObservationsWanted",
        message=ops.ObservationsWantedEvent(
            want_id=want_id,
            dataset=dataset,
            data_type=data_type,
            subjects=[ops.SubjectRef(entity_id=s) for s in subjects],
            business_date=day,
            standing=standing,
            valid_from_ns=valid_from_ns,
            valid_until_ns=valid_until_ns,
        ),
    )


def committed(name: str) -> Any:
    """One of the answers committed under responses/."""
    root = Path(__file__).resolve().parents[1] / "src" / "finra" / "responses"
    return json.loads((root / name).read_text("utf-8"))
