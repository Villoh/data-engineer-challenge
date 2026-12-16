"""Immutable, pre-aggregated copy of the read model. Built once per load, queried without any I/O."""

from __future__ import annotations

import heapq
import logging
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from retail.application.kpis.models import (
    CountryDaily,
    CountryDay,
    CountryTotals,
    StoreDay,
    StoreKpis,
    StoreTotals,
    TopProduct,
)
from retail.ports.reading import Freshness, ModelDayAgg, StoreDayAgg, StoreInfo

log = logging.getLogger(__name__)

ZERO = Decimal(0)
_CENT, _BASIS_POINT = Decimal("0.01"), Decimal("0.0001")


def _round(value: Decimal, step: Decimal = _CENT) -> Decimal:
    return value.quantize(step, rounding=ROUND_HALF_UP)


def _total(values: Iterable[Decimal]) -> Decimal:
    return _round(sum(values, ZERO))


def _dates(start: date, end: date) -> Iterable[date]:
    return (start + timedelta(days=i) for i in range((end - start).days + 1))


class _ModelSeries:
    """Running totals of one model in one country, by date: any period is two bisects and a subtraction."""

    def __init__(self) -> None:
        self.name = self.family = ""
        self._dates: list[date] = []
        self._units = [0]  # _units[i] = units of the first i dates
        self._sales = [ZERO]

    def add(self, row: ModelDayAgg) -> None:
        """Rows must arrive in date order: the last one carries the current name and family."""
        if self._dates and self._dates[-1] == row.business_date:
            self._units[-1] += row.units
            self._sales[-1] += row.sales_net_eur
        else:
            self._dates.append(row.business_date)
            self._units.append(self._units[-1] + row.units)
            self._sales.append(self._sales[-1] + row.sales_net_eur)
        self.name, self.family = row.model_name, row.family

    def between(self, start: date, end: date) -> tuple[int, Decimal] | None:
        lo, hi = bisect_left(self._dates, start), bisect_right(self._dates, end)
        if lo == hi:
            return None
        return self._units[hi] - self._units[lo], self._sales[hi] - self._sales[lo]


class Snapshot:
    def __init__(
        self,
        freshness: Freshness | None,
        stores: Sequence[StoreInfo],
        store_days: Iterable[StoreDayAgg],
        model_days: Iterable[ModelDayAgg],
    ) -> None:
        self.freshness = freshness
        self.stores = sorted(stores, key=lambda s: s.store_code)
        self._store_by_code = {s.store_code: s for s in self.stores}
        self._store_days: dict[str, dict[date, StoreDayAgg]] = defaultdict(dict)
        self._country_days: dict[str, dict[date, CountryTotals]] = defaultdict(dict)
        self._models: dict[str, dict[str, _ModelSeries]] = defaultdict(lambda: defaultdict(_ModelSeries))
        self._index_store_days(store_days)
        for row in sorted(model_days, key=lambda r: r.business_date):
            self._models[row.country_code][row.model_code].add(row)

    def _index_store_days(self, rows: Iterable[StoreDayAgg]) -> None:
        unknown: set[str] = set()
        for row in rows:
            store = self._store_by_code.get(row.store_code)
            if store is None:
                unknown.add(row.store_code)
                continue
            self._store_days[row.store_code][row.business_date] = row
            days = self._country_days[store.country_code]
            before = days.get(row.business_date, CountryTotals(0, 0, ZERO, ZERO))
            days[row.business_date] = CountryTotals(
                before.tickets + row.tickets,
                before.sales_units + row.sales_units,
                before.sales_net_eur + row.sales_net_eur,
                before.returns_net_eur + row.returns_net_eur,
            )
        if unknown:
            log.warning("event=unknown_stores_ignored stores=%s", ",".join(sorted(unknown)))

    def country_daily(self, country: str, start: date, end: date) -> CountryDaily:
        by_day = self._country_days.get(country, {})
        days, rows = [], []
        for day in _dates(start, end):
            agg = by_day.get(day)
            if agg is None:
                days.append(CountryDay(0, 0, ZERO, ZERO, day, False))
                continue
            rows.append(agg)
            days.append(
                CountryDay(
                    agg.tickets,
                    agg.sales_units,
                    _round(agg.sales_net_eur),
                    _round(agg.returns_net_eur),
                    day,
                    True,
                )
            )
        totals = CountryTotals(
            sum(r.tickets for r in rows),
            sum(r.sales_units for r in rows),
            _total(r.sales_net_eur for r in rows),
            _total(r.returns_net_eur for r in rows),
        )
        return CountryDaily(days, totals)

    def store_kpis(self, store_code: str, start: date, end: date) -> StoreKpis | None:
        store = self._store_by_code.get(store_code)
        if store is None:
            return None
        by_day = self._store_days.get(store_code, {})
        days, rows = [], []
        for day in _dates(start, end):
            agg = by_day.get(day)
            if agg is None:
                days.append(StoreDay(day, False, 0, 0, ZERO, ZERO, 0, ZERO))
                continue
            rows.append(agg)
            days.append(
                StoreDay(
                    day,
                    True,
                    agg.tickets,
                    agg.sales_units,
                    _round(agg.sales_net_local),
                    _round(agg.sales_net_eur),
                    agg.returns_units,
                    _round(agg.returns_net_local),
                )
            )
        sales_units = sum(r.sales_units for r in rows)
        returns_units = sum(r.returns_units for r in rows)
        totals = StoreTotals(
            tickets=sum(r.tickets for r in rows),
            sales_units=sales_units,
            sales_net_local=_total(r.sales_net_local for r in rows),
            sales_net_eur=_total(r.sales_net_eur for r in rows),
            returns_units=returns_units,
            returns_net_local=_total(r.returns_net_local for r in rows),
            returns_rate=_round(Decimal(returns_units) / sales_units, _BASIS_POINT) if sales_units else None,
        )
        return StoreKpis(store, days, totals)

    def top_products(self, country: str, start: date, end: date, limit: int) -> list[TopProduct]:
        ranked = []
        for code, series in self._models.get(country, {}).items():
            total = series.between(start, end)
            if total is not None:
                units, sales = total
                ranked.append((-_round(sales), code, units, series))
        best = heapq.nsmallest(limit, ranked, key=lambda r: r[:2])  # sales descending, then model_code
        return [
            TopProduct(rank, code, series.name, series.family, units, -negative_sales)
            for rank, (negative_sales, code, units, series) in enumerate(best, start=1)
        ]
