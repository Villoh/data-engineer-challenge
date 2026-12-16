"""The Snowflake loader and the dbt build against a real account. Skipped unless SNOWFLAKE_* is set.

Runs in a schema prefix of its own (the configured one plus a random suffix) and drops it afterwards.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from retail.application.ingest.kafka_loader import load_kafka_messages
from retail.config import ConfigError, SnowflakeSettings
from retail.infrastructure.dbt import DbtTransformer
from retail.infrastructure.snowflake.connection import connect
from retail.infrastructure.snowflake.warehouse_writer import snowflake_warehouse
from retail.ports.warehouse import PipelineRun
from tests.application.ingest.helpers import FIXTURES
from tests.fakes.bus import InMemoryBus

pytestmark = pytest.mark.snowflake

LAYERS = ("BRONZE", "SILVER", "GOLD")


@pytest.fixture(scope="module")
def settings() -> SnowflakeSettings:
    try:
        base = SnowflakeSettings.from_env()
    except ConfigError as error:
        pytest.skip(str(error))
    own = replace(base, schema_prefix=f"{base.schema_prefix}IT{uuid.uuid4().hex[:6].upper()}_")
    yield own
    for layer in LAYERS:
        connection = connect(own, schema="PUBLIC", query_tag="retail-ingest-test")
        try:
            connection.cursor().execute(f"DROP SCHEMA IF EXISTS {own.schema_prefix}{layer} CASCADE")
        finally:
            connection.close()


@pytest.fixture(scope="module")
def warehouse(settings):
    warehouse = snowflake_warehouse(settings)
    warehouse.ensure_objects()
    yield warehouse
    warehouse.close()


def total(store: str, day: date, sales_net: str) -> dict:
    return {
        "BUSINESS_DATE": day,
        "STORE_CODE": store,
        "CURRENCY": "EUR",
        "TICKETS": 3,
        "SALES_UNITS": 7,
        "SALES_NET": Decimal(sales_net),
        "RETURNS_UNITS": 0,
        "RETURNS_NET": Decimal("0.00"),
    }


KEY = ("BUSINESS_DATE", "STORE_CODE")


def test_ensure_objects_can_run_again(warehouse):
    warehouse.ensure_objects()


def test_insert_new_skips_keys_that_exist_and_repeated_keys_in_the_batch(warehouse):
    day = date(2026, 10, 1)
    rows = [
        total("ES-BCN-001", day, "10.50"),
        total("ES-MAD-001", day, "20.00"),
        total("ES-BCN-001", day, "99.99"),
    ]

    assert warehouse.insert_new("CONTROL_TOTALS", rows, KEY) == 2
    assert warehouse.insert_new("CONTROL_TOTALS", rows, KEY) == 0
    assert warehouse.insert_new("CONTROL_TOTALS", [total("ES-VGO-001", day, "5.00")], KEY) == 1


def test_a_run_is_recorded_and_found_again(warehouse):
    run = PipelineRun(
        run_id=uuid.uuid4().hex,
        kind="run-day",
        from_date=date(2026, 10, 1),
        to_date=date(2026, 10, 6),
        last_business_date=date(2026, 10, 6),
        started_at=datetime(2026, 10, 7, 12, 0, tzinfo=UTC),
        finished_at=datetime(2026, 10, 7, 12, 5, tzinfo=UTC),
        status="SUCCESS",
    )

    warehouse.record_run(run)

    assert warehouse.last_successful_run() == run


def test_loaded_exports_see_the_files_in_pos_b_lines(warehouse):
    row = {
        "SOURCE_FILE": "2026-10-06.csv.gz",
        "SOURCE_SHA256": "ab" * 32,
        "EXPORT_DATE": date(2026, 10, 6),
        "ROW_NO": 2,
    }

    warehouse.insert_new("POS_B_LINES", [row], ("SOURCE_FILE", "ROW_NO"))

    assert ("2026-10-06.csv.gz", "ab" * 32) in warehouse.loaded_exports()


def test_fifty_thousand_rows_load_in_bulk_and_a_second_call_inserts_none(warehouse, capsys):
    rows = [
        {
            "KAFKA_TOPIC": "bench",
            "KAFKA_PARTITION": 0,
            "KAFKA_OFFSET": offset,
            "KAFKA_KEY": "ES-BCN-001",
            "KAFKA_TIMESTAMP_MS": 1760000000000 + offset,
            "SCHEMA_VERSION": "3",
            "RAW_VALUE": f'{{"ticket_id":"ES-BCN-001-20261007-{offset:05d}","lines":[]}}' + " " * 800,
        }
        for offset in range(50_000)
    ]
    key = ("KAFKA_TOPIC", "KAFKA_PARTITION", "KAFKA_OFFSET")

    started = time.perf_counter()
    inserted = warehouse.insert_new("POS_A_MESSAGES", rows, key)
    seconds = time.perf_counter() - started
    again = warehouse.insert_new("POS_A_MESSAGES", rows, key)

    with capsys.disabled():
        print(f"\n[snowflake] insert_new of {len(rows)} rows took {seconds:.1f} s")
    assert (inserted, again) == (50_000, 0)
    assert seconds < 120


def test_a_hundred_thousand_messages_go_from_the_bus_to_bronze_in_batches(warehouse, capsys):
    ticket = next(
        json.loads(line)
        for line in (FIXTURES / "pos_a" / "tickets.jsonl").read_text().splitlines()
        if json.loads(line)["case"] == "sale_float"
    )
    bus = InMemoryBus()
    for number in range(100_000):
        value = ticket["value"].replace("ES-VGO-001-20261007-00062", f"ES-VGO-001-20261007-{number:06d}")
        bus.publish("pos-a.tickets", ticket["key"], value.encode(), {"schema-version": b"3"})

    started = time.perf_counter()
    inserted = load_kafka_messages(bus.consumer(["pos-a.tickets"], "it"), warehouse)
    seconds = time.perf_counter() - started

    with capsys.disabled():
        print(f"\n[snowflake] load_kafka_messages of 100000 messages took {seconds:.1f} s")
    assert inserted == 100_000
    assert seconds < 60
    assert bus.consumer(["pos-a.tickets"], "it").poll() == []  # committed


def test_dbt_builds_the_models_on_the_bronze_tables_of_the_run(settings, warehouse, monkeypatch):
    monkeypatch.setenv("SNOWFLAKE_SCHEMA_PREFIX", settings.schema_prefix)

    DbtTransformer().build()
