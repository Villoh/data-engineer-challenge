"""Bronze load of pos-a.tickets and catalog.products: insert first, commit after, PII out, rejects counted."""

from __future__ import annotations

from datetime import datetime

import pytest

from retail.application.ingest.kafka_loader import load_kafka_messages
from retail.domain.models import RejectReason
from tests.application.ingest.helpers import envelopes, publish
from tests.application.ingest.memory_warehouse import InMemoryWarehouse
from tests.fakes.bus import InMemoryBus

TICKETS, CATALOG = "pos-a.tickets", "catalog.products"
GROUP = "ingest-test"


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


# --- idempotency and commit order ----------------------------------------------------------------


def test_reading_everything_again_inserts_nothing(bus):
    warehouse = InMemoryWarehouse()
    load(bus, warehouse)
    snapshot = {table: list(rows) for table, rows in warehouse.tables.items()}

    again = load_kafka_messages(bus.consumer([TICKETS, CATALOG], "another-group"), warehouse)

    assert again == 0
    assert {table: list(rows) for table, rows in warehouse.tables.items()} == snapshot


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
