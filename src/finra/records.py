"""The typed records the pages answer, for a person's page and an agent's
tool alike: the data role's common records (`meridian.roles.data`), each
extended with FINRA's own fields -- Connection's FINRA section, and
Datasets' **Symbols**. The Connection page is `read_connection`, the
Datasets page `read_datasets`, each answering what its page shows.

A data plugin's pages show its connection and its datasets, never the data:
short volume is the reading roles' to show. So neither record holds a
figure; each says how FINRA was reached and what the plugin serves of it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from meridian.roles import data


@dataclass(frozen=True)
class ConnectionRead(data.ConnectionRead):
    """Connection's common fields, then FINRA's: the head's status and what
    it means, where it reads, why it waits (the settings missing, named),
    whether a token is held ("set" or "not set", never its value), the last
    status FINRA answered, how many records are kept current, and the
    answers kept."""

    state: str = ""
    said: str = ""
    source: str = ""
    waiting: str = ""
    token: str = "not set"
    last_status: int = 0
    per_second: int = 0
    kept_current: int = 0
    kept_current_at: str = ""
    responses_kept: int = 0
    kept_for: str = ""


@dataclass(frozen=True)
class SymbolRead:
    """One wanted record, as "Symbols" lists it: the symbol it is asked as,
    or why none, and the last trade date recorded for it."""

    subject: str
    symbol: str = ""
    why: str = ""
    last_date: str = ""
    kept_current: bool = False


@dataclass(frozen=True)
class DatasetsRead(data.DatasetsRead):
    """Datasets' common fields, then FINRA's: its terms in words, and each
    wanted record with its symbol ("Symbols")."""

    served: list[data.Served] = field(default_factory=list)
    wants: list[data.WantHeard] = field(default_factory=list)  # type: ignore[assignment]
    terms: str = ""
    symbols: list[SymbolRead] = field(default_factory=list)
