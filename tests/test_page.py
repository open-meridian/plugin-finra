"""The two pages under Manage, and their read tools: what each shows, to
whom, that a missing credential is named and never shown, and that no
figure is shown."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from meridian.testing import PageClient

from finra.page import CONNECTION, DATASETS, figures, hold, pages

from conftest import SHORT_VOLUME, TWO, ZZXA, ZZXB, feed, want

#: Figures the committed answers hold, none of which a page may show.
FIGURES = ("40997.890456", "16399.156182")


@pytest.fixture
def client(tmp_path: Path) -> PageClient:
    work = feed(tmp_path)

    async def run() -> None:
        await work.on_observations_wanted(want("w-day", [ZZXA, TWO], day="2026-12-04"))
        await work.on_observations_wanted(want("w-standing", [ZZXB], standing=True))

    asyncio.run(run())
    hold(work)
    return PageClient(pages)


def test_each_page_is_managed_alone(client: PageClient) -> None:
    served = {(r.page.path, r.level): r.response.status for r in client.every_page()}
    assert served == {
        (CONNECTION, "admin"): 200,
        (CONNECTION, "write"): 403,
        (CONNECTION, "read"): 403,
        (DATASETS, "admin"): 200,
        (DATASETS, "write"): 403,
        (DATASETS, "read"): 403,
    }
    client.assert_no_account_data(*FIGURES)


def test_connection_says_how_finra_is_reached(client: PageClient) -> None:
    text = client.get(CONNECTION, "admin").text
    assert text.index("<h2>Key</h2>") < text.index("<tr data-finra>") < text.index("<h2>Limits")
    assert "<h2>Sessions</h2>" not in text and "Does not stream" in text
    assert "Token not set" in text  # sample data holds no token
    assert "<tr data-pace>" in text and "10 requests a second at most" in text
    assert "1 records, each evening at 18:30 New York" in text


def test_datasets_lists_the_dataset_and_each_wanted_record(client: PageClient) -> None:
    text = client.get(DATASETS, "admin").text
    tabs = ["Served <span", "Wants <span", "Symbols <span", ">Terms</a>"]
    assert [text.index(t) for t in tabs] == sorted(text.index(t) for t in tabs)
    assert SHORT_VOLUME in text and "<h2>Subjects</h2>" in text
    symbols = client.get(DATASETS, "admin", view="symbols").text
    assert symbols.count("<tr data-symbol=") == 3
    assert "several symbols ZZXA, ZZXB" in symbols and "Fri 04 Dec 2026" in symbols
    terms = client.get(DATASETS, "admin", view="terms").text
    assert "non-commercial" in terms and "not short interest" in terms
    assert 'data-symbol="INS-TWO"' in client.get(DATASETS, "admin", q="several").text


def test_a_missing_credential_is_named_never_shown(tmp_path: Path) -> None:
    from finra.api import LiveApi
    from finra.limits import Limiter

    work = feed(tmp_path)
    work.use(LiveApi("an-id", "", Limiter()), "finra_client_secret is not set")
    hold(work)
    text = PageClient(pages).get(CONNECTION, "admin").text
    assert "Waiting: finra_client_secret is not set" in text and "an-id" not in text
    (connection, *_) = figures(work.status, work)
    assert "finra_client_secret" in str(connection)
