"""The settings read back: the credential missing is named, never shown."""

from __future__ import annotations

from finra.settings import config_from


def test_each_missing_setting_is_named() -> None:
    assert config_from({}).waiting == "finra_client_id and finra_client_secret are not set"
    assert config_from({"finra_client_id": "an-id"}).waiting == "finra_client_secret is not set"
    both = config_from({"finra_client_id": " an-id ", "finra_client_secret": "s"})
    assert both.waiting == "" and both.client_id == "an-id"


def test_the_secret_is_never_in_the_configs_repr() -> None:
    config = config_from({"finra_client_id": "an-id", "finra_client_secret": "do-not-print"})
    assert "do-not-print" not in repr(config)
