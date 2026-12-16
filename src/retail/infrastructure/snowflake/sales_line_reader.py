"""SalesLineReader over GOLD.V_SALES_LINES, for the reconciliation. Read-only."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from snowflake.connector.errors import Error

from retail.config import SnowflakeSettings
from retail.domain.models import Channel, EnrichedLine, LineType
from retail.infrastructure.snowflake.connection import connect
from retail.ports.warehouse import SalesLineReader

CHUNK_ROWS = 10_000
# The view has no event_ts; the reconciliation does not compare it.
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
COLUMNS = (
    "TICKET_ID, LINE_NO, LINE_TYPE, BUSINESS_DATE, STORE_CODE, REGION, SKU, FAMILY, LIST_PRICE_EUR, "
    "CHANNEL, QUANTITY, NET_AMOUNT_LOCAL, CURRENCY, NET_AMOUNT_EUR"
)


class Connection(Protocol):
    def cursor(self) -> Any: ...

    def close(self) -> None: ...


def _money(value: Any) -> Decimal:
    # Through str so a driver that hands out floats cannot leak binary artefacts.
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _line(row: tuple[Any, ...]) -> EnrichedLine:
    (
        ticket,
        line_no,
        line_type,
        day,
        store,
        region,
        sku,
        family,
        list_price,
        channel,
        quantity,
        net_local,
        currency,
        net_eur,
    ) = row
    return EnrichedLine(
        ticket_id=ticket,
        line_no=int(line_no),
        line_type=LineType(line_type),
        business_date=day,
        store_code=store,
        region=region,
        sku=sku,
        family=family,
        list_price_eur=_money(list_price),
        channel=Channel(channel),
        quantity=int(quantity),
        net_amount_local=_money(net_local),
        currency=currency,
        net_amount_eur=_money(net_eur),
        event_ts=EPOCH,
    )


class SnowflakeSalesLines(SalesLineReader):
    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect
        self._session: Connection | None = None

    def sales_lines(self) -> Iterator[EnrichedLine]:
        """Streams the view in chunks: it can hold hundreds of thousands of rows."""
        self._session = self._connect()
        cursor = self._session.cursor()
        try:
            cursor.execute(f"SELECT {COLUMNS} FROM V_SALES_LINES")
            while rows := cursor.fetchmany(CHUNK_ROWS):
                yield from map(_line, rows)
        finally:
            with suppress(Error):
                cursor.close()
            self.close()

    def close(self) -> None:
        session, self._session = self._session, None
        if session is not None:
            session.close()


def snowflake_sales_lines(settings: SnowflakeSettings) -> SnowflakeSalesLines:
    return SnowflakeSalesLines(lambda: connect(settings, schema="GOLD", query_tag="retail-reconcile"))
