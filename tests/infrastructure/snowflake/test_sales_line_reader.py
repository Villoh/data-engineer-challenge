"""SnowflakeSalesLines against a fake cursor: the SELECT it sends and how it turns rows into lines."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from retail.domain.models import Channel, EnrichedLine, LineType
from retail.infrastructure.snowflake.sales_line_reader import SnowflakeSalesLines

COLUMNS = (
    "TICKET_ID, LINE_NO, LINE_TYPE, BUSINESS_DATE, STORE_CODE, REGION, SKU, FAMILY, LIST_PRICE_EUR, "
    "CHANNEL, QUANTITY, NET_AMOUNT_LOCAL, CURRENCY, NET_AMOUNT_EUR"
)


class Cursor:
    def __init__(self, rows) -> None:
        self._rows, self.executed, self.chunk_sizes = list(rows), [], []

    def execute(self, sql: str) -> None:
        self.executed.append(" ".join(sql.split()))

    def fetchmany(self, size: int):
        self.chunk_sizes.append(size)
        chunk, self._rows = self._rows[:size], self._rows[size:]
        return chunk

    def close(self) -> None:
        pass


class Connection:
    def __init__(self, rows) -> None:
        self.cursor_ = Cursor(rows)
        self.closed = 0

    def cursor(self) -> Cursor:
        return self.cursor_

    def close(self) -> None:
        self.closed += 1


ROW = (
    "ES-VGO-001-20261007-00062",
    1,
    "SALE",
    date(2026, 10, 7),
    "ES-VGO-001",
    "IBERIA-NORTE",
    "723088-802-S",
    "VESTIDOS",
    Decimal("37.95"),
    "STORE",
    2,
    Decimal("62.73"),
    "EUR",
    Decimal("62.73"),
)


def test_every_row_of_the_view_becomes_an_enriched_line_with_the_epoch_as_event_time():
    connection = Connection([ROW, (*ROW[:2], "RETURN", *ROW[3:9], "ONLINE", *ROW[10:])])

    lines = list(SnowflakeSalesLines(lambda: connection).sales_lines())

    assert lines[0] == EnrichedLine(
        ticket_id="ES-VGO-001-20261007-00062",
        line_no=1,
        line_type=LineType.SALE,
        business_date=date(2026, 10, 7),
        store_code="ES-VGO-001",
        region="IBERIA-NORTE",
        sku="723088-802-S",
        family="VESTIDOS",
        list_price_eur=Decimal("37.95"),
        channel=Channel.STORE,
        quantity=2,
        net_amount_local=Decimal("62.73"),
        currency="EUR",
        net_amount_eur=Decimal("62.73"),
        event_ts=datetime(1970, 1, 1, tzinfo=UTC),
    )
    assert (lines[1].line_type, lines[1].channel) == (LineType.RETURN, Channel.ONLINE)
    assert connection.cursor_.executed == [f"SELECT {COLUMNS} FROM V_SALES_LINES"]


def test_amounts_that_arrive_as_floats_become_exact_decimals():
    row = (*ROW[:8], 37.95, *ROW[9:11], 62.73, "EUR", 62.73)

    (line,) = SnowflakeSalesLines(lambda: Connection([row])).sales_lines()

    assert (line.list_price_eur, line.net_amount_local) == (Decimal("37.95"), Decimal("62.73"))


def test_a_large_view_is_read_in_chunks_not_all_at_once():
    connection = Connection([ROW] * 25_000)

    lines = SnowflakeSalesLines(lambda: connection).sales_lines()
    first = next(iter(lines))

    assert first.line_no == 1
    assert connection.cursor_.chunk_sizes == [10_000]  # only the first chunk was fetched
    assert len(list(lines)) == 24_999


def test_the_session_is_closed_when_the_rows_are_exhausted_or_on_close():
    connection = Connection([ROW])
    reader = SnowflakeSalesLines(lambda: connection)

    list(reader.sales_lines())
    reader.close()

    assert connection.closed == 1
