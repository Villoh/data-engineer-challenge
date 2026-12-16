"""Bronze loads of what the source serves over HTTP: stores, FX, control totals and pos-b exports.

Every load is idempotent through WarehouseWriter.insert_new and returns the rows it inserted.
A day the source has not published yet is skipped: the next run picks it up.
"""

from __future__ import annotations

import csv
import gzip
import io
import logging
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import asdict
from datetime import date, timedelta
from typing import Any

from retail.ports.source import ExportFile, NotPublishedError, SourceClient
from retail.ports.warehouse import WarehouseWriter

log = logging.getLogger(__name__)

# The CSV columns that become bronze columns. `loyalty_email` is PII and is never read.
POS_B_COLUMNS = (
    "ticket_id",
    "line_no",
    "store_code",
    "local_datetime",
    "sku",
    "qty",
    "unit_price",
    "discount",
    "gross_amount",
    "net_amount",
    "tax_amount",
    "currency",
)


def load_store_snapshots(source: SourceClient, warehouse: WarehouseWriter, start: date, end: date) -> int:
    rows = []
    for day in _days(start, end):
        try:
            snapshot = source.store_snapshot(day)
        except NotPublishedError:
            continue
        rows += [
            {"SNAPSHOT_DATE": day, **{name.upper(): value for name, value in asdict(store).items()}}
            for store in snapshot.stores
        ]
    return _insert(warehouse, "STORE_SNAPSHOTS", rows, ("SNAPSHOT_DATE", "STORE_CODE"))


def load_fx_rates(source: SourceClient, warehouse: WarehouseWriter, start: date, end: date) -> int:
    rows = [
        {"RATE_DATE": rate.rate_date, "CURRENCY": rate.currency, "UNITS_PER_EUR": rate.units_per_eur}
        for rate in source.fx_rates(start, end)
    ]
    return _insert(warehouse, "FX_RATES", rows, ("RATE_DATE", "CURRENCY"))


def load_control_totals(source: SourceClient, warehouse: WarehouseWriter, start: date, end: date) -> int:
    rows = []
    for day in _days(start, end):
        try:
            totals = source.control_totals(day)
        except NotPublishedError:
            continue
        rows += [
            {
                "BUSINESS_DATE": t.business_date,
                "STORE_CODE": t.store_code,
                "CURRENCY": t.currency,
                "TICKETS": t.tickets,
                "SALES_UNITS": t.sales_units,
                "SALES_NET": t.sales_net,
                "RETURNS_UNITS": t.returns_units,
                "RETURNS_NET": t.returns_net,
            }
            for t in totals
        ]
    return _insert(warehouse, "CONTROL_TOTALS", rows, ("BUSINESS_DATE", "STORE_CODE"))


def load_pos_b_exports(source: SourceClient, warehouse: WarehouseWriter, start: date, end: date) -> int:
    inserted = 0
    loaded = warehouse.loaded_exports()
    loaded_names = {name for name, _ in loaded}
    for export in source.list_exports(start, end):
        if (export.file, export.sha256) in loaded:
            continue
        if export.file in loaded_names:
            # shortcut: a file re-published under the same name is ignored, because the source publishes one
            # immutable file per day. Upgrade by adding SOURCE_SHA256 to the key of POS_B_LINES.
            log.warning("pos-b file published again with another sha256, ignored file=%s", export.file)
            continue
        try:
            payload = source.download_export(export)
        except NotPublishedError:
            continue
        inserted += _insert(warehouse, "POS_B_LINES", _pos_b_rows(export, payload), ("SOURCE_FILE", "ROW_NO"))
    return inserted


def _pos_b_rows(export: ExportFile, payload: bytes) -> Iterator[dict[str, Any]]:
    text = gzip.decompress(payload).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=";")
    for raw in reader:
        yield {
            "SOURCE_FILE": export.file,
            "SOURCE_SHA256": export.sha256,
            "EXPORT_DATE": export.export_date,
            "ROW_NO": reader.line_num,  # physical line: the header is line 1
            **{column.upper(): raw[column] for column in POS_B_COLUMNS},
        }


def _insert(
    warehouse: WarehouseWriter, table: str, rows: Iterable[Mapping[str, Any]], key: tuple[str, ...]
) -> int:
    inserted = warehouse.insert_new(table, list(rows), key)
    log.info("bronze load table=%s inserted=%d", table, inserted)
    return inserted


def _days(start: date, end: date) -> Iterator[date]:
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)
