"""FINRA's Reg SHO daily short-sale volume as an Open Meridian data plugin:
each wanted stock's or fund's short and total volume a trade date, recorded
as `Statistic` rows in one dataset, `finra_short_volume`.

It runs its data role class, `Lake` (feed.py's `Feed`, with its lifecycle
here), with `meridian.run` on the sidecar it is launched beside, declaring
its catalogue, its storage and its settings (declaration.py); `meridian.run`
delivers the settings, serves its two pages (page.py), hands it what the
lake wants of it, and sets the data role's figures on each heartbeat. It
asks FINRA when a reader wants a record, and keeps each standing want
current at 18:30 New York on weekdays (feed.py), at the pace limits.py
keeps. What FINRA answered is kept in the storage the deployment grants
(raw.py), and moved past its window as the settings say. It reads which of
its datasets a deployment admin has licensed, on start and every minute. It
holds nothing else: a restart asks FINRA again when wanted, and the lake
answers what it recorded before unchanged.

While the client ID or the secret is missing it asks FINRA nothing, and its
status and figures name the setting.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import meridian

from .api import api
from .declaration import DECLARATION, PORT
from .feed import Feed
from .limits import Limiter
from .page import figures, hold, pages
from .raw import RawStore
from .settings import Config, config_from

log = logging.getLogger("finra")

#: How often storage is tended past its window, in seconds: daily.
TEND_SECONDS = 86_400
#: How often the datasets' licences are read again.
LICENCES_SECONDS = 60


class Lake(Feed):
    """The data role's class with its lifecycle: `meridian.run` delivers each
    settings to `on_settings` -- the first before anything is heard -- and
    starts `run`, again after a backoff should it fail."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.config = Config()
        self.limiter = Limiter()

    async def on_settings(self, delivered: Any) -> None:
        """Apply each delivery of the settings: the credential, sample data on
        or off, and the answers' window, tended at once."""
        config = config_from(delivered.values)
        changed = (config.client_id, config.client_secret, config.sample_data) != (
            self.config.client_id, self.config.client_secret, self.config.sample_data
        )  # fmt: skip
        self.config = config
        if config.waiting and not config.sample_data:
            log.warning("waiting: %s", config.waiting)
        if changed or self.api.mode != ("synthetic" if config.sample_data else "live"):
            made = api(config.sample_data, config.client_id, config.client_secret, self.limiter)
            self.matched.clear()
            self.use(made, config.waiting)
        else:
            self.status.waiting = config.waiting
        await self.raw.tend(self.plugin, config.window_days, config.past_window, self.now())

    async def on_start(self) -> None:
        """Its storage read once registered: on an instance run as shards or
        with a standby pod, the shard's own folder."""
        await super().on_start()
        self.raw.open()

    async def on_stop(self) -> None:
        """Its storage forgotten: registered again, it is read afresh."""
        self.raw.close()
        await super().on_stop()

    async def run(self) -> None:
        """Standing wants kept current each evening, storage tended, and the
        licences read."""
        await asyncio.gather(self._evenings(), self._tend(), self._licences())

    async def _evenings(self) -> None:
        while True:
            wait = (self.next_keep_current() - self.now()).total_seconds()
            await asyncio.sleep(max(wait, 1.0))
            try:
                sent = await self.keep_current()
            except meridian.MeridianError as failed:
                self.status.error = f"the deployment refused a recording: {failed}"
                log.warning("standing wants not kept current: %s", failed)
                continue
            if sent:
                log.info("%d statistics recorded for standing wants", sent)

    async def _tend(self) -> None:
        while True:
            await asyncio.sleep(TEND_SECONDS)
            config = self.config
            await self.raw.tend(self.plugin, config.window_days, config.past_window, self.now())

    async def _licences(self) -> None:
        while True:
            try:
                await self.wants.read_licences()
            except meridian.MeridianError as failed:
                log.warning("the datasets' licences were not read this time: %s", failed)
            await asyncio.sleep(LICENCES_SECONDS)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    limiter = Limiter()
    waiting = Config().waiting
    lake = Lake(api(False, "", "", limiter), RawStore(), waiting=waiting)
    lake.limiter = limiter
    hold(lake)
    meridian.run(
        declaration=DECLARATION,
        roles=[lake],
        pages=pages,
        port=PORT,
        on_settings=lake.on_settings,
        figures=lambda: figures(lake.status, lake),
    )


if __name__ == "__main__":
    main()
