"""The catalogue and the settings, from code, as the deployment approves them."""

from __future__ import annotations

from meridian._settings import declared_by
from meridian.plugin.v1 import operations_pb2 as ops

from finra.declaration import DECLARATION
from finra.declared import TERMS


def test_one_dataset_of_statistics() -> None:
    (short,) = DECLARATION.catalogue
    assert short.key == "finra_short_volume"
    assert list(short.data_types) == ["meridian.v1.Statistic"]
    assert short.vendor == "FINRA (Financial Industry Regulatory Authority)"
    assert [ops.ObservationMode.Name(m) for m in short.modes] == ["OBSERVATION_MODE_PULL"]
    # Once a day, a rolling year, New York's day; consolidated: no venue, no calendar.
    assert short.cadence == 86400 and short.history == 365
    assert short.day_time_zone == "America/New_York" and not short.calendar_id
    assert not short.venue_id and short.gap_recovery == "backfill"


def test_finras_terms_in_words_and_no_licence() -> None:
    (short,) = DECLARATION.catalogue
    assert short.terms_and_pricing == TERMS and len(TERMS) <= 2000
    assert "non-commercial" in TERMS and "not short interest" in TERMS
    assert "Not affiliated with or endorsed by FINRA" in TERMS


def test_both_settings_required_the_secret_secret() -> None:
    settings = {s.name: s for s in declared_by(DECLARATION.settings)}
    client_id, secret = settings["finra_client_id"], settings["finra_client_secret"]
    assert client_id.required and not client_id.secret
    assert secret.required and secret.secret
    assert "sample_data" in settings


def test_the_answers_are_kept_in_storage() -> None:
    assert DECLARATION.storage is not None
    assert [k.name for k in DECLARATION.storage.kinds] == ["responses"]
