"""KpiReadModel over the gold serving objects (docs/referencia/gold.md). The connection sets the schema."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import closing
from datetime import UTC
from decimal import Decimal
from typing import Any, Protocol

from retail.ports.reading import Freshness, KpiReadModel, ModelDayAgg, StoreDayAgg, StoreInfo


class Connection(Protocol):
    def cursor(self) -> Any: ...

    def close(self) -> None: ...


def _money(value: Any) -> Decimal:
    # Through str so a driver that hands out floats cannot leak binary artefacts.
    return value if isinstance(value, Decimal) else Decimal(str(value))


class SnowflakeKpiReadModel(KpiReadModel):
    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def _query(self, sql: str) -> list[tuple[Any, ...]]:
        # shortcut: one login per read (a poll every 120 s) instead of a pooled session that could go stale
        with closing(self._connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute(sql)
            return cursor.fetchall()

    def freshness(self) -> Freshness | None:
        rows = self._query(
            "SELECT LAST_BUSINESS_DATE, FINISHED_AT FROM PIPELINE_RUNS "
            "WHERE STATUS = 'SUCCESS' ORDER BY FINISHED_AT DESC LIMIT 1"
        )
        if not rows or rows[0][0] is None:
            return None
        last_business_date, finished_at = rows[0]
        if finished_at.tzinfo is None:  # TIMESTAMP_NTZ is written in UTC
            finished_at = finished_at.replace(tzinfo=UTC)
        return Freshness(last_business_date, finished_at)

    def stores(self) -> Sequence[StoreInfo]:
        rows = self._query("SELECT STORE_CODE, COUNTRY_CODE, CURRENCY, REGION FROM V_STORE_CURRENT")
        return [StoreInfo(*row) for row in rows]

    def store_days(self) -> Sequence[StoreDayAgg]:
        rows = self._query(
            "SELECT STORE_CODE, BUSINESS_DATE, TICKETS, SALES_UNITS, SALES_NET_LOCAL, SALES_NET_EUR, "
            "RETURNS_UNITS, RETURNS_NET_LOCAL, RETURNS_NET_EUR FROM AGG_STORE_DAY"
        )
        return [
            StoreDayAgg(
                store_code=code,
                business_date=day,
                tickets=int(tickets),
                sales_units=int(units),
                sales_net_local=_money(local),
                sales_net_eur=_money(eur),
                returns_units=int(r_units),
                returns_net_local=_money(r_local),
                returns_net_eur=_money(r_eur),
            )
            for code, day, tickets, units, local, eur, r_units, r_local, r_eur in rows
        ]

    def model_days(self) -> Sequence[ModelDayAgg]:
        rows = self._query(
            "SELECT COUNTRY_CODE, MODEL_CODE, MODEL_NAME, FAMILY, BUSINESS_DATE, UNITS, SALES_NET_EUR "
            "FROM AGG_MODEL_COUNTRY_DAY"
        )
        return [
            ModelDayAgg(country, model, name, family, day, int(units), _money(sales))
            for country, model, name, family, day, units, sales in rows
        ]
