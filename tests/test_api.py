"""FINRA's Query API as the plugin asks it: the token fetched once and kept,
a 401 answered by one new token, nothing asked without both settings, a
body FINRA accepts, answers paged, and quantities kept as decimals."""

from __future__ import annotations

import base64
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from finra import api as finra_api
from finra.api import DATA_URL, TOKEN_URL, LiveApi, Waiting, parse_rows, query_body
from finra.limits import Limiter

from conftest import AT, committed

CLIENT_ID, SECRET = "client-for-tests", "secret-for-tests"


class Finra:
    """FINRA as a test stands it in: a token answer, then data answers, each
    request noted; `expired` refuses the next data call with a 401."""

    def __init__(self, rows: list[dict[str, Any]], total: int | None = None) -> None:
        self.rows = rows
        self.total = total
        self.asked: list[tuple[str, dict[str, str], bytes]] = []
        self.tokens = 0
        self.expired = 0

    def __call__(
        self, url: str, headers: dict[str, str], body: bytes
    ) -> tuple[int, dict[str, str], bytes]:
        self.asked.append((url, headers, body))
        if url.startswith(TOKEN_URL):
            self.tokens += 1
            answer = dict(committed("token.json"), access_token=f"token-{self.tokens}")
            return 200, {}, json.dumps(answer).encode()
        if self.expired:
            self.expired -= 1
            return 401, {}, b'{"error":"invalid_token"}'
        asked = json.loads(body)
        offset = int(asked.get("offset", 0))
        page = self.rows[offset : offset + 2] if self.total else self.rows
        headers = {"record-total": str(self.total or len(self.rows)), "record-offset": str(offset),
                   "record-max-limit": "5000"}  # fmt: skip
        return 200, headers, json.dumps(page).encode()

    def data_calls(self) -> list[tuple[str, dict[str, str], bytes]]:
        return [a for a in self.asked if a[0] == DATA_URL]


def live(
    finra: Finra, at: list[datetime], client_id: str = CLIENT_ID, secret: str = SECRET
) -> LiveApi:
    async def no_wait(_: float) -> None:
        return None

    return LiveApi(client_id, secret, Limiter(sleep=no_wait), now=lambda: at[0], send=finra)


ROWS = committed("ZZXA.json")[:3]


async def test_the_token_is_fetched_once_and_reused() -> None:
    finra, at = Finra(ROWS), [AT]
    api = live(finra, at)
    await api.query("ZZXA", date(2026, 12, 4), date(2026, 12, 4))
    at[0] = AT + timedelta(seconds=1000)
    await api.query("ZZXB", date(2026, 12, 4), date(2026, 12, 4))
    assert finra.tokens == 1
    (url, headers, body), *_ = finra.asked
    assert url == TOKEN_URL + "?grant_type=client_credentials" and body == b""
    assert (
        headers["Authorization"]
        == "Basic " + base64.b64encode(f"{CLIENT_ID}:{SECRET}".encode()).decode()
    )
    assert [h["Authorization"] for _, h, _ in finra.data_calls()] == ["Bearer token-1"] * 2
    # Kept until 60 seconds before it expires (1799 s), then fetched again.
    at[0] = AT + timedelta(seconds=1740)
    await api.query("ZZXA", date(2026, 12, 4), date(2026, 12, 4))
    assert finra.tokens == 2


async def test_a_401_fetches_one_new_token_and_retries_once() -> None:
    finra, at = Finra(ROWS), [AT]
    api = live(finra, at)
    finra.expired = 1
    answers = await api.query("ZZXA", date(2026, 12, 4), date(2026, 12, 4))
    assert finra.tokens == 2 and answers[-1].status == 200
    assert [h["Authorization"] for _, h, _ in finra.data_calls()] == [
        "Bearer token-1", "Bearer token-2"
    ]  # fmt: skip
    # Refused again after the new token: said, not asked a third time.
    finra.expired = 2
    answers = await api.query("ZZXA", date(2026, 12, 4), date(2026, 12, 4))
    assert answers[-1].status == 401 and finra.tokens == 3
    assert len(finra.data_calls()) == 4


@pytest.mark.parametrize(("client_id", "secret"), [("", SECRET), (CLIENT_ID, ""), ("", "")])
async def test_nothing_is_asked_without_both_settings(client_id: str, secret: str) -> None:
    finra = Finra(ROWS)
    api = live(finra, [AT], client_id, secret)
    with pytest.raises(Waiting):
        await api.query("ZZXA", date(2026, 12, 4), date(2026, 12, 4))
    assert finra.asked == []


async def test_the_body_filters_by_symbol_and_dates_and_never_sorts() -> None:
    finra = Finra(ROWS)
    await live(finra, [AT]).query("BRK/B", date(2026, 11, 6), date(2026, 12, 4))
    ((url, headers, body),) = finra.data_calls()
    asked = json.loads(body)
    assert asked == query_body("BRK/B", date(2026, 11, 6), date(2026, 12, 4))
    assert "sortFields" not in asked and asked["limit"] == 5000
    assert asked["compareFilters"] == [{
        "compareType": "EQUAL",
        "fieldName": "securitiesInformationProcessorSymbolIdentifier",
        "fieldValue": "BRK/B",
    }]  # fmt: skip
    assert asked["dateRangeFilters"] == [
        {"fieldName": "tradeReportDate", "startDate": "2026-11-06", "endDate": "2026-12-04"}
    ]
    assert headers["Accept"] == "application/json"


async def test_an_answer_past_the_limit_is_paged_by_offset() -> None:
    finra = Finra(committed("ZZXA.json")[:5], total=5)
    answers = await live(finra, [AT]).query("ZZXA", date(2026, 11, 6), date(2026, 11, 9))
    assert [json.loads(b).get("offset", 0) for _, _, b in finra.data_calls()] == [0, 2, 4]
    assert sum(len(parse_rows(a.body)) for a in answers) == 5


def test_quantities_stay_decimal() -> None:
    body = b'[{"shortParQuantity": 4454408.868847, "totalParQuantity": 4823, "x": 0}]'
    (row,) = parse_rows(body)
    assert row["shortParQuantity"] == Decimal("4454408.868847")
    assert isinstance(row["shortParQuantity"], Decimal)
    assert isinstance(row["totalParQuantity"], Decimal) and row["totalParQuantity"] == 4823
    assert not any(isinstance(v, float) for v in row.values())


async def test_the_sample_answers_hold_three_symbols_and_an_update() -> None:
    synthetic = finra_api.SyntheticApi(lambda: AT)
    assert sorted(synthetic.answers) == ["ZZX/C", "ZZXA", "ZZXB"]
    first = await synthetic.query("ZZXA", date(2026, 12, 4), date(2026, 12, 4))
    second = await synthetic.query("ZZXA", date(2026, 12, 4), date(2026, 12, 4))
    assert parse_rows(first[0].body) != parse_rows(second[0].body)
    assert len(parse_rows(first[0].body)) == 3  # three facilities
    (none,) = await synthetic.query("ZZZZ", date(2026, 12, 4), date(2026, 12, 4))
    assert parse_rows(none.body) == []
    assert all(a.fetched_at.tzinfo is UTC for a in first)
