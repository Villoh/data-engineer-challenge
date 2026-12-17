"""Bronze loads of what the source serves over HTTP: stores, FX, control totals and pos-b exports."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import date
from decimal import Decimal

from retail.application.ingest.source_loaders import (
    load_control_totals,
    load_fx_rates,
    load_pos_b_exports,
    load_store_snapshots,
)
from retail.domain.models import ControlTotal
from retail.ports.source import ExportFile, NotPublishedError
from tests.application.ingest.helpers import FIXTURES, csv_lines, export, fixture_fx, fixture_snapshots
from tests.application.ingest.memory_warehouse import InMemoryWarehouse
from tests.fakes.source import FakeSource

# --- store snapshots -----------------------------------------------------------------------------


def test_each_published_snapshot_is_loaded_with_every_store():
    snapshots = fixture_snapshots()
    source = FakeSource(as_of=date(2026, 10, 20), snapshots=snapshots)
    warehouse = InMemoryWarehouse()

    inserted = load_store_snapshots(source, warehouse, date(2026, 10, 1), date(2026, 10, 31))

    published = [day for day in snapshots if day < date(2026, 10, 20)]
    expected = [
        {"SNAPSHOT_DATE": day, **{name.upper(): value for name, value in asdict(store).items()}}
        for day in published
        for store in snapshots[day].stores
    ]
    assert inserted == len(expected)
    assert warehouse.rows("STORE_SNAPSHOTS") == expected
    assert warehouse.keys["STORE_SNAPSHOTS"] == ("SNAPSHOT_DATE", "STORE_CODE")


# --- fx rates ------------------------------------------------------------------------------------


def test_published_fx_rates_are_loaded_as_decimals():
    # Thursday 1st to Monday 5th: weekdays only, nothing for the weekend.
    source = FakeSource(as_of=date(2026, 10, 6), fx=fixture_fx())
    warehouse = InMemoryWarehouse()

    inserted = load_fx_rates(source, warehouse, date(2026, 10, 1), date(2026, 10, 31))

    rows = warehouse.rows("FX_RATES")
    assert inserted == len(rows) == 6
    assert {row["RATE_DATE"] for row in rows} == {date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 5)}
    assert {row["CURRENCY"] for row in rows} == {"GBP", "MXN"}
    expected = next(r for r in fixture_fx() if r.rate_date == date(2026, 10, 2) and r.currency == "GBP")
    row = next(r for r in rows if r["RATE_DATE"] == date(2026, 10, 2) and r["CURRENCY"] == "GBP")
    assert row["UNITS_PER_EUR"] == expected.units_per_eur
    assert isinstance(row["UNITS_PER_EUR"], Decimal)
    assert warehouse.keys["FX_RATES"] == ("RATE_DATE", "CURRENCY")


# --- control totals ------------------------------------------------------------------------------


def total(store: str, day: date, currency: str, sales_net: str) -> ControlTotal:
    return ControlTotal(store, day, currency, 12, 30, Decimal(sales_net), 2, Decimal("19.90"))


def control_source(as_of: date) -> FakeSource:
    return FakeSource(
        as_of=as_of,
        control_totals={
            date(2026, 10, 1): [total("ES-BCN-001", date(2026, 10, 1), "EUR", "1500.25")],
            date(2026, 10, 2): [
                total("ES-BCN-001", date(2026, 10, 2), "EUR", "1620.00"),
                total("GB-LON-001", date(2026, 10, 2), "GBP", "980.40"),
            ],
            date(2026, 10, 3): [total("ES-BCN-001", date(2026, 10, 3), "EUR", "10.00")],
        },
    )


def test_control_totals_are_loaded_for_each_published_day():
    warehouse = InMemoryWarehouse()

    inserted = load_control_totals(
        control_source(date(2026, 10, 3)), warehouse, date(2026, 10, 1), date(2026, 10, 5)
    )

    # 10-03 is not published yet (the clock is on it) and 10-04/05 have nothing: skipped, not fatal.
    assert inserted == 3
    assert warehouse.rows("CONTROL_TOTALS")[-1] == {
        "BUSINESS_DATE": date(2026, 10, 2),
        "STORE_CODE": "GB-LON-001",
        "CURRENCY": "GBP",
        "TICKETS": 12,
        "SALES_UNITS": 30,
        "SALES_NET": Decimal("980.40"),
        "RETURNS_UNITS": 2,
        "RETURNS_NET": Decimal("19.90"),
    }
    assert warehouse.keys["CONTROL_TOTALS"] == ("BUSINESS_DATE", "STORE_CODE")


# --- pos-b exports -------------------------------------------------------------------------------

COLUMNS = {
    "SOURCE_FILE",
    "SOURCE_SHA256",
    "EXPORT_DATE",
    "ROW_NO",
    "TICKET_ID",
    "LINE_NO",
    "STORE_CODE",
    "LOCAL_DATETIME",
    "SKU",
    "QTY",
    "UNIT_PRICE",
    "DISCOUNT",
    "GROSS_AMOUNT",
    "NET_AMOUNT",
    "TAX_AMOUNT",
    "CURRENCY",
}


def pos_b_source(*exports: tuple[ExportFile, bytes], as_of: date = date(2026, 11, 1)) -> FakeSource:
    return FakeSource(
        as_of=as_of,
        exports=[e for e, _ in exports],
        export_payloads={e.file: payload for e, payload in exports},
    )


def test_the_loyalty_email_never_reaches_a_row():
    before, payload = export("2026-10-06.csv.gz", "export_before_v42.csv", date(2026, 10, 6))
    assert "@" in (FIXTURES / "pos_b" / "export_before_v42.csv").read_text()  # the fixture does carry PII
    warehouse = InMemoryWarehouse()

    load_pos_b_exports(pos_b_source((before, payload)), warehouse, date(2026, 10, 1), date(2026, 10, 31))

    assert not any("@" in str(value) for row in warehouse.rows("POS_B_LINES") for value in row.values())
    assert not any("LOYALTY" in name for row in warehouse.rows("POS_B_LINES") for name in row)


def test_redelivered_and_zero_quantity_rows_are_kept_for_silver_to_decide():
    before, payload = export("2026-10-06.csv.gz", "export_before_v42.csv", date(2026, 10, 6))
    warehouse = InMemoryWarehouse()

    load_pos_b_exports(pos_b_source((before, payload)), warehouse, date(2026, 10, 1), date(2026, 10, 31))

    rows = warehouse.rows("POS_B_LINES")
    duplicated = [r for r in rows if (r["TICKET_ID"], r["LINE_NO"]) == ("03726100600141", "1")]
    assert [r["ROW_NO"] for r in duplicated] == [8, 12]
    assert any(r["QTY"] == "0" for r in rows)


def test_amount_columns_are_loaded_as_exported_even_when_the_tpv_swapped_them():
    after, payload = export("2026-10-14.csv.gz", "export_after_v42.csv", date(2026, 10, 14))
    warehouse = InMemoryWarehouse()

    load_pos_b_exports(pos_b_source((after, payload)), warehouse, date(2026, 10, 1), date(2026, 10, 31))

    first = csv_lines("export_after_v42.csv")[1].split(";")
    row = warehouse.rows("POS_B_LINES")[0]
    assert (row["GROSS_AMOUNT"], row["NET_AMOUNT"]) == (first[8], first[9])


def test_an_export_that_is_not_published_yet_is_skipped_and_the_rest_still_load():
    before = export("2026-10-06.csv.gz", "export_before_v42.csv", date(2026, 10, 6))
    after = export("2026-10-14.csv.gz", "export_after_v42.csv", date(2026, 10, 14))

    class OneNotPublished(FakeSource):
        def download_export(self, export: ExportFile) -> bytes:
            if export.file == "2026-10-14.csv.gz":
                raise NotPublishedError(export.file)
            return super().download_export(export)

    plain = pos_b_source(before, after)
    source = OneNotPublished(as_of=plain.as_of, exports=plain.exports, export_payloads=plain.export_payloads)
    warehouse = InMemoryWarehouse()

    load_pos_b_exports(source, warehouse, date(2026, 10, 1), date(2026, 10, 31))

    assert {row["SOURCE_FILE"] for row in warehouse.rows("POS_B_LINES")} == {"2026-10-06.csv.gz"}


class CountingSource(FakeSource):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.downloads: list[str] = []

    def download_export(self, export: ExportFile) -> bytes:
        self.downloads.append(export.file)
        return super().download_export(export)


def counting_source(*exports: tuple[ExportFile, bytes]) -> CountingSource:
    return CountingSource(
        as_of=date(2026, 11, 1),
        exports=[e for e, _ in exports],
        export_payloads={e.file: payload for e, payload in exports},
    )


def test_a_file_already_in_bronze_is_not_downloaded_again():
    before = export("2026-10-06.csv.gz", "export_before_v42.csv", date(2026, 10, 6))
    after = export("2026-10-14.csv.gz", "export_after_v42.csv", date(2026, 10, 14))
    warehouse = InMemoryWarehouse()
    load_pos_b_exports(counting_source(before), warehouse, date(2026, 10, 1), date(2026, 10, 31))

    source = counting_source(before, after)
    inserted = load_pos_b_exports(source, warehouse, date(2026, 10, 1), date(2026, 10, 31))

    assert source.downloads == ["2026-10-14.csv.gz"]
    assert inserted == after[0].records


def test_a_file_published_again_with_another_sha_is_ignored_with_a_warning(caplog):
    before = export("2026-10-06.csv.gz", "export_before_v42.csv", date(2026, 10, 6))
    warehouse = InMemoryWarehouse()
    load_pos_b_exports(counting_source(before), warehouse, date(2026, 10, 1), date(2026, 10, 31))
    republished = ExportFile("pos-b", date(2026, 10, 6), "2026-10-06.csv.gz", 5, "0" * 64)
    source = counting_source((republished, b"never read"))

    with caplog.at_level(logging.WARNING):
        inserted = load_pos_b_exports(source, warehouse, date(2026, 10, 1), date(2026, 10, 31))

    assert (inserted, source.downloads) == (0, [])
    assert any("2026-10-06.csv.gz" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)
