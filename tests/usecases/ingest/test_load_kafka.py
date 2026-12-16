"""Bronze load of pos-a.tickets and catalog.products: insert first, commit after, PII out, rejects counted."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from retail.application.ingest.kafka_loader import load_kafka_messages
from retail.domain.models import RejectReason
from retail.domain.pii import redact_pii
from tests.fakes.bus import InMemoryBus
from tests.usecases.ingest.memory_warehouse import InMemoryWarehouse

FIXTURES = Path(__file__).parents[2] / "fixtures"
TICKETS, CATALOG = "pos-a.tickets", "catalog.products"
GROUP = "ingest-test"


def envelopes(path: str) -> list[dict]:
    return [json.loads(line) for line in (FIXTURES / path).read_text().splitlines() if line.strip()]


def publish(bus: InMemoryBus, topic: str, envelope: dict) -> None:
    headers = {name: value.encode() for name, value in envelope["headers"].items()}
    bus.publish(topic, envelope["key"], envelope["value"].encode(), headers)


@pytest.fixture
def tickets() -> list[dict]:
    return envelopes("pos_a/tickets.jsonl")


@pytest.fixture
def catalog() -> list[dict]:
    return envelopes("catalog/changes.jsonl")


@pytest.fixture
def bus(tickets, catalog) -> InMemoryBus:
    bus = InMemoryBus()
    for envelope in tickets:
        publish(bus, TICKETS, envelope)
    for envelope in catalog:
        publish(bus, CATALOG, envelope)
    return bus


def load(bus: InMemoryBus, warehouse: InMemoryWarehouse, **kwargs) -> int:
    return load_kafka_messages(bus.consumer([TICKETS, CATALOG], GROUP), warehouse, **kwargs)


# --- what lands in bronze ------------------------------------------------------------------------


def test_every_message_lands_in_the_table_of_its_topic(bus, tickets, catalog):
    warehouse = InMemoryWarehouse()

    inserted = load(bus, warehouse)

    assert inserted == len(tickets) + len(catalog)
    assert len(warehouse.rows("POS_A_MESSAGES")) == len(tickets)
    assert len(warehouse.rows("CATALOG_MESSAGES")) == len(catalog)
    for table in ("POS_A_MESSAGES", "CATALOG_MESSAGES"):
        assert warehouse.keys[table] == ("KAFKA_TOPIC", "KAFKA_PARTITION", "KAFKA_OFFSET")


def test_a_row_carries_the_kafka_coordinates_the_key_and_the_schema_version(bus, tickets):
    warehouse = InMemoryWarehouse()
    load(bus, warehouse)

    first = tickets[0]
    assert warehouse.rows("POS_A_MESSAGES")[0] == {
        "KAFKA_TOPIC": TICKETS,
        "KAFKA_PARTITION": 0,
        "KAFKA_OFFSET": 0,
        "KAFKA_KEY": first["key"],
        "KAFKA_TIMESTAMP_MS": 0,
        "SCHEMA_VERSION": first["headers"]["schema-version"],
        "RAW_VALUE": redact_pii(first["value"]),
    }


def test_a_message_without_the_schema_version_header_gets_none(bus):
    warehouse = InMemoryWarehouse()
    load(bus, warehouse)

    assert all(row["SCHEMA_VERSION"] is None for row in warehouse.rows("CATALOG_MESSAGES"))


def test_batches_smaller_than_the_topic_load_everything_once(bus, tickets, catalog):
    warehouse = InMemoryWarehouse()

    assert load(bus, warehouse, batch_size=5) == len(tickets) + len(catalog)


# --- PII ---------------------------------------------------------------------------------------


def test_no_email_reaches_any_bronze_table(bus, tickets):
    assert any("@" in envelope["value"] for envelope in tickets)  # the fixtures do carry PII
    warehouse = InMemoryWarehouse()

    load(bus, warehouse)

    for table, rows in warehouse.tables.items():
        assert not any("@" in str(v) for row in rows.values() for v in row.values()), table


def test_the_email_of_a_truncated_message_is_redacted_too(bus):
    bus.publish(TICKETS, "ES-BCN-001", b'{"ticket_id":"T-1","customer":{"email":"ana.perez@example.com', {})
    warehouse = InMemoryWarehouse()

    load(bus, warehouse)

    stored = [r for r in warehouse.rows("POS_A_MESSAGES") if r["RAW_VALUE"].startswith('{"ticket_id":"T-1"')]
    assert len(stored) == 1
    assert "@" not in stored[0]["RAW_VALUE"]


# --- rejects -----------------------------------------------------------------------------------


def test_messages_the_parser_rejects_still_land_in_bronze_and_in_rejects(bus, tickets):
    warehouse = InMemoryWarehouse()
    cases = {e["case"]: offset for offset, e in enumerate(tickets)}

    load(bus, warehouse)

    assert {(r["REF"], r["REASON"]) for r in warehouse.rows("REJECTS")} == {
        (f"{TICKETS}:0:{cases['malformed_json']}", RejectReason.MALFORMED_JSON),
        (f"{TICKETS}:0:{cases['heartbeat']}", RejectReason.NOT_A_TICKET),
    }
    assert warehouse.keys["REJECTS"] == ("SOURCE", "REF")
    stored_offsets = {r["KAFKA_OFFSET"] for r in warehouse.rows("POS_A_MESSAGES")}
    assert {cases["malformed_json"], cases["heartbeat"]} <= stored_offsets
    for reject in warehouse.rows("REJECTS"):
        assert reject["SOURCE"] == TICKETS
        assert reject["DETAIL"]
        assert isinstance(reject["REJECTED_AT"], datetime)


def test_a_truncated_message_with_an_email_keeps_the_email_out_of_rejects(bus):
    bus.publish(TICKETS, "ES-BCN-001", b'{"ticket_id":"T-1","customer":{"email":"ana.perez@example.com', {})
    warehouse = InMemoryWarehouse()

    load(bus, warehouse)

    assert not any("@" in str(v) for row in warehouse.rows("REJECTS") for v in row.values())


def test_catalog_messages_the_parser_rejects_go_to_rejects_too(bus, catalog):
    bus.publish(CATALOG, "X-1", b'{"seq":1,"op":"X","changed_at":"2026-10-01T00:00:00Z","sku":"X-1"}')
    bus.publish(CATALOG, "X-2", b'{"seq":2,"op":"I","sku":"X-')
    warehouse = InMemoryWarehouse()

    load(bus, warehouse)

    first, second = len(catalog), len(catalog) + 1
    assert {
        (r["SOURCE"], r["REF"], r["REASON"]) for r in warehouse.rows("REJECTS") if r["SOURCE"] == CATALOG
    } == {
        (CATALOG, f"{CATALOG}:0:{first}", RejectReason.INVALID_VALUE),
        (CATALOG, f"{CATALOG}:0:{second}", RejectReason.MALFORMED_JSON),
    }
    assert len(warehouse.rows("CATALOG_MESSAGES")) == len(catalog) + 2


# --- idempotency and commit order ----------------------------------------------------------------


def test_reading_everything_again_inserts_nothing(bus):
    warehouse = InMemoryWarehouse()
    load(bus, warehouse)
    snapshot = {table: list(rows) for table, rows in warehouse.tables.items()}

    again = load_kafka_messages(bus.consumer([TICKETS, CATALOG], "another-group"), warehouse)

    assert again == 0
    assert {table: list(rows) for table, rows in warehouse.tables.items()} == snapshot


def test_everything_is_committed_once_it_is_inserted(bus):
    load(bus, InMemoryWarehouse())

    assert bus.consumer([TICKETS, CATALOG], GROUP).poll() == []


class Crash(RuntimeError):
    pass


class FailingWarehouse(InMemoryWarehouse):
    """Raises on the nth insert into a message table, like Snowflake going away mid-run."""

    def __init__(self, fail_on_message_insert: int) -> None:
        super().__init__()
        self._left = fail_on_message_insert

    def insert_new(self, table, rows, key):
        if table in ("POS_A_MESSAGES", "CATALOG_MESSAGES"):
            self._left -= 1
            if self._left == 0:
                raise Crash(table)
        return super().insert_new(table, rows, key)


def test_a_failed_insert_commits_nothing_of_its_batch(bus):
    warehouse = FailingWarehouse(fail_on_message_insert=2)

    with pytest.raises(Crash):
        load(bus, warehouse, batch_size=5)

    # Batch 1 (offsets 0-4) is in bronze and committed; batch 2 failed and is read again.
    assert len(warehouse.rows("POS_A_MESSAGES")) == 5
    assert bus.consumer([TICKETS, CATALOG], GROUP).poll()[0].offset == 5


def test_a_crash_between_insert_and_commit_re_reads_without_inserting_twice(bus, tickets, catalog):
    class CrashOnFirstCommit:
        def __init__(self, inner) -> None:
            self._inner, self._crashed = inner, False

        def commit(self) -> None:
            if not self._crashed:
                self._crashed = True
                raise Crash("before commit")
            self._inner.commit()

        def __getattr__(self, name):
            return getattr(self._inner, name)

    warehouse = InMemoryWarehouse()
    with pytest.raises(Crash):
        load_kafka_messages(
            CrashOnFirstCommit(bus.consumer([TICKETS, CATALOG], GROUP)), warehouse, batch_size=5
        )
    assert len(warehouse.rows("POS_A_MESSAGES")) == 5  # inserted, never committed

    restarted = load(bus, warehouse, batch_size=5)

    assert restarted == len(tickets) + len(catalog) - 5  # the first five were re-read and skipped
    assert len(warehouse.rows("POS_A_MESSAGES")) == len(tickets)
    assert len(warehouse.rows("CATALOG_MESSAGES")) == len(catalog)
