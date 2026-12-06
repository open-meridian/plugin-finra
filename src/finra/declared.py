"""What this version declares beside its role, `data`, built from code and
used twice: `__main__` registers with it, and `meridian plugin upload` reads
it from the built image (pyproject.toml's `[tool.meridian] declaration`).

**The catalogue: one dataset, `finra_short_volume`.** FINRA's Reg SHO daily
short-sale volume for a listed stock or fund, as two `Statistic` rows a
trade date -- short volume and total volume, in shares, summed over every
FINRA facility that reported them:

- `vendor` FINRA, through its Query API; no aggregator;
- `modes`: pulled, when a reader wants a record; a standing want is kept
  current once a day;
- `cadence` a day: FINRA publishes each trade date's figures by 18:00 New
  York;
- `history` 365 days: FINRA's API serves a rolling twelve months;
- its day New York's; no calendar, and no venue: the figures are
  consolidated across FINRA's facilities;
- its terms in plain words (`TERMS`), and no licence declared: a
  deployment admin sets the licence on the Data sources page;
- a gap asked again (`gap_recovery` `backfill`).

**Storage:** FINRA's answers (raw.py), archivable, ten years by default.
"""

from __future__ import annotations

from meridian import DatasetDeclaration
from meridian.declaration import RecordKind

from .raw import DEFAULT_WINDOW_DAYS, RESPONSES

SHORT_VOLUME = "finra_short_volume"
KEYS = (SHORT_VOLUME,)

VENDOR = "FINRA (Financial Industry Regulatory Authority)"
STATISTIC = "meridian.v1.Statistic"
#: A trade date's figures, once a day.
CADENCE = 86_400
#: FINRA's rolling twelve months.
HISTORY = 365
DAY_TIME_ZONE = "America/New_York"

#: FINRA's terms, in plain words, as docs/terms.md gives them.
TERMS = (
    "FINRA's Query API, with your firm's own FINRA API credential (a Public credential is "
    "enough). FINRA's API terms grant a non-exclusive licence to authorised users; forbid "
    "making the data available to others unless FINRA's specific terms allow it, building a "
    "competing product, and sharing credentials; ask that FINRA be named as owner and source. "
    "FINRA's specific terms for equity data limit use to non-commercial personal or "
    "professional use, and allow redistribution to end users only for their non-commercial "
    "use, without a fee, with FINRA identified. Whether your firm's use fits is yours to "
    "settle with FINRA; record it in this dataset's licence on Data sources. Short-sale "
    "volume is not short interest. Not affiliated with or endorsed by FINRA."
)

CATALOGUE = [
    DatasetDeclaration(
        key=SHORT_VOLUME,
        vendor=VENDOR,
        data_types=[STATISTIC],
        modes=["pull"],
        cadence=CADENCE,
        history=HISTORY,
        terms_and_pricing=TERMS,
        gap_recovery="backfill",
        day_time_zone=DAY_TIME_ZONE,
    )
]

RESPONSES_KIND = RecordKind(RESPONSES, "Raw responses", window_days=DEFAULT_WINDOW_DAYS)
