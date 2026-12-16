"""Final rejections of the stream go to the rejected topic; pending lines never do, and a broken topic
never stops the enriched flow."""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from pathlib import Path

import jsonschema
import pytest

from retail.domain.models import RejectReason
from tests.application.enrichment.support import (
    FakeTime,
    SpySource,
    make_service,
    pending,
    publish_catalog,
    publish_ticket,
    published,
    ticket_with,
)
from tests.fakes.bus import InMemoryBus
from tests.fakes.rejections import InMemoryRejectionSink
from tests.unit.fixtures import catalog_messages, ticket_message

SCHEMA = json.loads((Path(__file__).parents[2] / "contract" / "sales-rejected.schema.json").read_text())
NOW = datetime(2026, 11, 12, 9, 30, tzinfo=UTC)
UNKNOWN_STORE = "XX-XXX-999"
SALE_SKU = "723088-802-S"  # the SKU of the sale_float ticket


@pytest.fixture
def bus() -> InMemoryBus:
    bus = InMemoryBus()
    publish_catalog(bus)
    return bus


@pytest.fixture
def sink() -> InMemoryRejectionSink:
    return InMemoryRejectionSink()


def started(bus, sink, source=None, time=None):
    service = make_service(bus, source or SpySource(), time, rejections=sink, clock=lambda: NOW)
    service.start()
    return service


def rejected(sink: InMemoryRejectionSink) -> list[tuple[str, dict]]:
    documents = sink.documents()
    for _, document in documents:
        jsonschema.validate(document, SCHEMA)
    return documents


def settle_a_day_later(service, source: SpySource, time: FakeTime) -> None:
    """The ticket day (10-07) is not published at first; then the clock passes it."""
    source.as_of = date(2026, 10, 9)
    time.advance(5)
    service.step()
    service.step()


# --- what is published ---


def test_an_unusable_message_is_published_with_its_reason_and_its_position(bus, sink):
    service = started(bus, sink)
    publish_ticket(bus, ticket_message("sale_float"))
    publish_ticket(bus, ticket_message("heartbeat"))
    publish_ticket(bus, ticket_message("malformed_json"))

    service.step()

    [(heartbeat_key, heartbeat), (broken_key, broken)] = rejected(sink)
    assert heartbeat_key == "pos-a.tickets/0/1"
    assert heartbeat["reason"] == "NOT_A_TICKET"
    assert (heartbeat["source_topic"], heartbeat["partition"], heartbeat["offset"]) == ("pos-a.tickets", 0, 1)
    assert heartbeat["source_key"] == "store"
    assert heartbeat["rejected_at"] == "2026-11-12T09:30:00Z"
    assert json.loads(heartbeat["payload"]) == json.loads(ticket_message("heartbeat"))
    assert broken_key == "pos-a.tickets/0/2"
    assert broken["reason"] == "MALFORMED_JSON"
    assert [key for key, _ in published(bus)] == ["ES-VGO-001-20261007-00062-1"]  # the sale still flows


def test_a_bad_catalog_message_is_published_too(bus, sink):
    bus.publish("catalog.products", "BAD", b"not json at all")
    service = started(bus, sink)

    service.step()

    [(key, document)] = rejected(sink)
    assert key == f"catalog.products/0/{len(catalog_messages())}"
    assert document["source_topic"] == "catalog.products"
    assert document["reason"] == "MALFORMED_JSON"
    assert document["payload"] == "not json at all"


def test_the_sink_is_flushed_once_per_cycle_that_rejected_something(bus, sink):
    service = started(bus, sink)
    publish_ticket(bus, ticket_message("sale_float"))
    service.step()
    assert sink.flushes == 0

    publish_ticket(bus, ticket_message("heartbeat"))
    publish_ticket(bus, ticket_message("malformed_json"))
    service.step()
    assert sink.flushes == 1


# --- only FINAL rejections ---


def test_an_unknown_store_is_published_only_once_its_day_is_settled(bus, sink):
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 8))
    service = started(bus, sink, source, time)
    publish_ticket(bus, ticket_with(store_code=UNKNOWN_STORE))  # sold on 10-07

    service.step()
    assert sink.records == []  # the store may still appear in a snapshot

    settle_a_day_later(service, source, time)

    [(key, document)] = rejected(sink)
    assert key == "pos-a.tickets/0/0"
    assert (document["reason"], document["detail"]) == ("UNKNOWN_STORE", UNKNOWN_STORE)
    assert json.loads(document["payload"])["ticket_id"] == "ES-VGO-001-20261007-00062"


def test_a_ticket_with_several_lines_is_one_rejection_not_one_per_line(bus, sink):
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 8))
    service = started(bus, sink, source, time)
    publish_ticket(bus, ticket_with("sale_str_amounts", store_code=UNKNOWN_STORE, ts="2026-10-07T16:27:51Z"))
    service.step()

    settle_a_day_later(service, source, time)

    assert len(sink.records) == 1


def test_a_line_waiting_for_its_product_is_never_published_as_a_rejection(sink):
    late_bus = InMemoryBus()
    publish_catalog(late_bus, [r for r in catalog_messages() if json.loads(r)["sku"] != SALE_SKU])
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 8))
    service = started(late_bus, sink, source, time)
    publish_ticket(late_bus, ticket_message("sale_float"))
    service.step()

    settle_a_day_later(service, source, time)  # days later and the product is still missing

    assert service.waiting_for_product == 1
    assert sink.records == []

    publish_catalog(late_bus, [r for r in catalog_messages() if json.loads(r)["sku"] == SALE_SKU])
    time.advance(5)
    service.step()
    assert len(published(late_bus)) == 1
    assert sink.records == []


# --- personal data ---


def test_a_rejected_ticket_never_carries_the_customer(bus, sink):
    raw = ticket_with("sale_with_customer", store_code=UNKNOWN_STORE)
    customer = json.loads(ticket_message("sale_with_customer"))["customer"]
    service = started(bus, sink)  # every fixture day is already published: the rejection is final
    publish_ticket(bus, raw)

    service.step()

    [(_, value)] = sink.records
    assert b"customer" not in value
    assert customer["email"].encode() not in value
    assert customer["loyalty_id"].encode() not in value


# --- a broken rejected topic never stops the enriched flow ---


def test_a_publish_failure_is_counted_and_logged_and_the_enriched_flow_goes_on(bus, sink, caplog):
    sink.fail_publish = True
    service = started(bus, sink)
    publish_ticket(bus, ticket_message("sale_float"))
    publish_ticket(bus, ticket_message("heartbeat"))

    with caplog.at_level(logging.ERROR):
        service.step()

    assert [key for key, _ in published(bus)] == ["ES-VGO-001-20261007-00062-1"]
    assert service.rejected == {RejectReason.NOT_A_TICKET: 1}
    assert service.reject_publish_failures == 1
    assert pending(bus) == 0  # the offsets still advance
    assert any(r.levelno == logging.ERROR and "reject" in r.getMessage().lower() for r in caplog.records)


def test_records_that_are_not_delivered_are_counted_and_do_not_hold_the_commit(bus, sink, caplog):
    service = started(bus, sink)
    publish_ticket(bus, ticket_message("sale_float"))
    publish_ticket(bus, ticket_message("heartbeat"))
    sink.undelivered = 1

    with caplog.at_level(logging.ERROR):
        service.step()

    assert service.reject_publish_failures == 1
    assert len(published(bus)) == 1
    assert pending(bus) == 0
    assert any(r.levelno == logging.ERROR and "reject" in r.getMessage().lower() for r in caplog.records)


def test_the_counter_of_published_rejections_excludes_the_failed_ones(bus, sink):
    service = started(bus, sink)
    publish_ticket(bus, ticket_message("heartbeat"))
    publish_ticket(bus, ticket_message("malformed_json"))
    sink.undelivered = 1

    service.step()

    assert (service.rejects_published, service.reject_publish_failures) == (1, 1)


def test_without_a_sink_rejections_are_only_counted_and_logged(bus):
    service = make_service(bus, SpySource())
    service.start()
    publish_ticket(bus, ticket_message("heartbeat"))

    service.step()

    assert service.rejected == {RejectReason.NOT_A_TICKET: 1}
    assert pending(bus) == 0
