"""Stores and FX kept in memory, following the source clock. Products come from the catalog topic."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import date, timedelta

from retail.domain.enrichment import ReferenceData
from retail.domain.models import StoreRecord
from retail.domain.products import ProductTimeline
from retail.domain.stores import build_store_timeline
from retail.ports.source import NotPublishedError, SourceClient, SourceClock, SourceError

logger = logging.getLogger(__name__)

# The first rates of the period may need the last published day before it.
FX_LOOKBACK = timedelta(days=10)


class ReferenceFeed:
    def __init__(
        self,
        source: SourceClient,
        refresh_every_s: float = 5.0,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source, self._refresh_every_s, self._now = source, refresh_every_s, now
        self.products = ProductTimeline()
        self.data = ReferenceData({}, self.products, [])
        self.as_of = date.min
        self._snapshots: dict[date, list[StoreRecord]] = {}
        self._next_day: date | None = None
        self._checked_at = 0.0

    def load(self) -> None:
        """The first load. It must succeed: without stores every ticket would be rejected."""
        self._reload(self._source.clock())
        self._checked_at = self._now()

    def refresh(self) -> bool:
        """Reload when the source clock moved, at most once per interval. True when the data was replaced.

        A source outage keeps the data we have: the next attempt catches up.
        """
        if self._now() - self._checked_at < self._refresh_every_s:
            return False
        self._checked_at = self._now()
        try:
            clock = self._source.clock()
            if clock.as_of == self.as_of:
                return False
            self._reload(clock)
        except SourceError as error:
            logger.warning("reference refresh failed, keeping the current data error=%s", error)
            return False
        return True

    def _reload(self, clock: SourceClock) -> None:
        day = self._next_day or clock.period_start
        while day < clock.as_of:
            try:
                self._snapshots[day] = list(self._source.store_snapshot(day).stores)
            except NotPublishedError:
                break
            day += timedelta(days=1)
            self._next_day = day
        rates = list(self._source.fx_rates(clock.period_start - FX_LOOKBACK, clock.as_of - timedelta(days=1)))
        self.data = ReferenceData(build_store_timeline(self._snapshots), self.products, rates)
        self.as_of = clock.as_of
        logger.info(
            "reference loaded as_of=%s snapshots=%d rates=%d", self.as_of, len(self._snapshots), len(rates)
        )
