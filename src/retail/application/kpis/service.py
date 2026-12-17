from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime

from retail.application.kpis.errors import InvalidParams, ReadModelUnavailable, StoreNotFound
from retail.application.kpis.models import CountryDaily, StoreKpis, TopProduct
from retail.application.kpis.snapshot import Snapshot
from retail.ports import metrics as m
from retail.ports.metrics import Metrics, NoOpMetrics
from retail.ports.reading import Freshness, KpiReadModel, StoreInfo

log = logging.getLogger(__name__)

MAX_DAYS = 92


def _check_period(start: date, end: date) -> None:
    if start > end:
        raise InvalidParams("from must not be after to")
    if (end - start).days >= MAX_DAYS:
        raise InvalidParams(f"the range must not exceed {MAX_DAYS} days")


class KpiService:
    """Serves KPIs from an in-memory snapshot. The read model is only touched by refresh()."""

    def __init__(
        self,
        read_model: KpiReadModel,
        metrics: Metrics | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._read_model = read_model
        self._metrics, self._clock = metrics or NoOpMetrics(), clock
        self._snapshot: Snapshot | None = None  # None: nothing was ever loaded (not the same as empty)

    def refresh(self) -> bool:
        """Reload when the warehouse marker changed. True when new data was loaded."""
        # The marker is read before the data: a load that lands in between is picked up by the next refresh.
        freshness = self._read_model.freshness()
        if freshness is None:
            if self._snapshot is None:
                self._snapshot = Snapshot(None, (), (), ())
            return False
        current = self._snapshot.freshness if self._snapshot else None
        if current is not None and current.loaded_at == freshness.loaded_at:
            return False
        rm = self._read_model
        self._snapshot = Snapshot(freshness, rm.stores(), rm.store_days(), rm.model_days())
        self._metrics.inc(m.API_RELOADS)
        self._metrics.set_gauge(m.API_SNAPSHOT_LOADED_TS, freshness.loaded_at.timestamp())
        return True

    def record_age(self) -> None:
        """Age of the snapshot right now, set at every scrape so it is not frozen at the last poll."""
        freshness = self._snapshot.freshness if self._snapshot else None
        if freshness is not None:
            self._metrics.set_gauge(m.API_SNAPSHOT_AGE, (self._clock() - freshness.loaded_at).total_seconds())

    def try_refresh(self) -> None:
        try:
            self.refresh()
        except Exception:  # no port error type, and a dead poller would serve stale data forever
            self._metrics.inc(m.API_RELOAD_FAILURES)
            log.exception("event=kpi_refresh_failed")

    def poll(self, stop: threading.Event, interval: float) -> None:
        while not stop.wait(interval):
            self.try_refresh()

    @contextmanager
    def running(self, interval: float) -> Iterator[None]:
        """First load now (a failing one does not stop the caller), then a poller until the block ends."""
        self.try_refresh()
        stop = threading.Event()
        poller = threading.Thread(target=self.poll, args=(stop, interval), name="kpi-poller", daemon=True)
        poller.start()
        try:
            yield
        finally:
            stop.set()
            poller.join()

    def _loaded(self) -> Snapshot:
        if self._snapshot is None:
            raise ReadModelUnavailable("the warehouse has not been read successfully yet")
        return self._snapshot

    def freshness(self) -> Freshness | None:
        return self._loaded().freshness

    def stores(self, country: str | None = None) -> list[StoreInfo]:
        return [s for s in self._loaded().stores if country in (None, s.country_code)]

    def country_daily(self, country: str, start: date, end: date) -> CountryDaily:
        _check_period(start, end)
        return self._loaded().country_daily(country, start, end)

    def store_kpis(self, store_code: str, start: date, end: date) -> StoreKpis:
        _check_period(start, end)
        result = self._loaded().store_kpis(store_code, start, end)
        if result is None:
            raise StoreNotFound(f"unknown store {store_code}")
        return result

    def top_products(self, country: str, start: date, end: date, limit: int) -> list[TopProduct]:
        _check_period(start, end)
        return self._loaded().top_products(country, start, end, limit)
