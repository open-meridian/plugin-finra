"""The plugin's settings, declared to the SDK, and what it makes of them.

In the data role's order: no `environment` (FINRA's API has one site); the
credential; then the role's sample data.

- `finra_client_id` and `finra_client_secret` -- the deployment's own FINRA
  API credential, from developer.finra.org (a Public credential is enough),
  both required, the secret secret. While either is missing the sidecar
  names it, nothing is asked of FINRA, and the dataset shows not entitled
  at the vendor. Sample data still runs without them. The secret is set
  through the dashboard's Settings form, never read back, logged or put in
  a page; an agent never types it.
- `sample_data` -- a developer's setting: the answers committed under
  responses/ in place of FINRA, for trying the plugin without a credential.

The SDK declares the storage's two settings from the declaration's kind:
`responses_window_days` and `responses_past_window`. Their names are the
SDK's, and read here only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import meridian

from .raw import DEFAULT_WINDOW_DAYS, RESPONSES

CLIENT_ID = "finra_client_id"
CLIENT_SECRET = "finra_client_secret"
SAMPLE_DATA = "sample_data"
WINDOW = f"{RESPONSES}_window_days"
PAST_WINDOW = f"{RESPONSES}_past_window"


@meridian.settings
class Declared:
    """The settings as declared, in the data role's order."""

    finra_client_id: str = meridian.setting(
        "FINRA API client ID",
        required=True,
        description=(
            "Your FINRA API client ID (developer.finra.org, a Public credential is enough). "
            "Without it the plugin asks FINRA nothing."
        ),
    )
    finra_client_secret: str = meridian.setting(
        "FINRA API client secret",
        required=True,
        secret=True,
        description="Your FINRA API client secret, issued with the client ID.",
    )
    sample_data: bool = meridian.sample_data(
        description=(
            "Serve FINRA answers committed with the plugin instead of asking FINRA: three "
            "fictitious symbols over twenty trade days. Runs without the credential. "
            "Development deployments only."
        )
    )


DECLARED = Declared


@dataclass(frozen=True)
class Config:
    client_id: str = ""
    client_secret: str = field(default="", repr=False)
    sample_data: bool = False
    window_days: int = DEFAULT_WINDOW_DAYS
    past_window: str = "kept"

    @property
    def waiting(self) -> str:
        """Why FINRA is not asked: the settings missing, named; empty where
        both are set."""
        missing = [
            name
            for name, value in ((CLIENT_ID, self.client_id), (CLIENT_SECRET, self.client_secret))
            if not value
        ]
        if not missing:
            return ""
        return f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not set"


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def config_from(values: Mapping[str, object]) -> Config:
    """The configuration a delivery of the settings says."""
    window = values.get(WINDOW)
    past = values.get(PAST_WINDOW)
    return Config(
        client_id=_text(values.get(CLIENT_ID)),
        client_secret=_text(values.get(CLIENT_SECRET)),
        sample_data=values.get(SAMPLE_DATA) is True,
        window_days=window if isinstance(window, int) and window > 0 else DEFAULT_WINDOW_DAYS,
        past_window=past if isinstance(past, str) and past else "kept",
    )
