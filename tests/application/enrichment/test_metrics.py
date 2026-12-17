"""What the stream measures: publication latency, the pending queue, freshness, counters and the summary line.

Everything goes through the Metrics port; the tests use the in-memory fake and a clock they move by hand.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest

from retail.domain.models import RejectReason
from retail.ports import metrics as m
from retail.ports.metrics import NoOpMetrics
from tests.application.enrichment.support import (
    SpySource,
    make_service,
    publish_catalog,
    publish_ticket,
    ticket_with,
)
from tests.fakes.bus import InMemoryBus
from tests.fakes.metrics import InMemoryMetrics
from tests.fakes.rejections import InMemoryRejectionSink
from tests.unit.fixtures import catalog_messages, ticket_message

START = datetime(2026, 11, 12, 9, 30, tzinfo=UTC)
LATE_SKU = "723088-802-S"  # the SKU of the sale_float ticket
UNKNOWN_STORE = "XX-XXX-999"


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)

    def ms_ago(self, seconds: float) -> int:
        return int((self.now - timedelta(seconds=seconds)).timestamp() * 1000)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def metrics() -> InMemoryMetrics:
    return InMemoryMetrics()


@pytest.fixture
def bus() -> InMemoryBus:
    bus = InMemoryBus()
    publish_catalog(bus)
    return bus


@pytest.fixture
def late_bus() -> InMemoryBus:
    """The catalog lacks LATE_SKU: its insert comes after the sale, as in the real source."""
    bus = InMemoryBus()
    publish_catalog(bus, [r for r in catalog_messages() if json.loads(r)["sku"] != LATE_SKU])
    return bus


def started(bus, metrics, clock, **options):
    service = make_service(bus, SpySource(), metrics=metrics, clock=clock, **options)
    service.start()
    return service


# --- counters ---


def test_every_published_line_is_counted(bus, metrics, clock):
    service = started(bus, metrics, clock)
    publish_ticket(bus, ticket_message("sale_str_amounts"))  # 4 lines

    service.step()

    assert metrics.counter_value(m.STREAM_ENRICHED) == 4


def test_final_rejections_are_counted_by_reason_and_pending_lines_are_not(late_bus, metrics, clock):
    service = started(late_bus, metrics, clock)
    publish_ticket(late_bus, ticket_message("heartbeat"))
    publish_ticket(late_bus, ticket_message("malformed_json"))
    publish_ticket(late_bus, ticket_message("sale_float"))  # waits for its product

    service.step()

    assert metrics.counter_value(m.STREAM_REJECTED, reason="NOT_A_TICKET") == 1
    assert metrics.counter_value(m.STREAM_REJECTED, reason="MALFORMED_JSON") == 1
    assert metrics.counter_value(m.STREAM_REJECTED, reason="UNKNOWN_PRODUCT") == 0
    assert metrics.counter_value(m.STREAM_ENRICHED) == 0


def test_rejects_that_could_not_be_published_are_counted_apart(bus, metrics, clock):
    sink = InMemoryRejectionSink()
    service = started(bus, metrics, clock, rejections=sink)
    publish_ticket(bus, ticket_message("heartbeat"))
    publish_ticket(bus, ticket_message("malformed_json"))
    sink.undelivered = 1

    service.step()

    assert metrics.counter_value(m.STREAM_REJECTS_PUBLISHED) == 1
    assert metrics.counter_value(m.STREAM_REJECT_PUBLISH_FAILURES) == 1


# --- publication latency: input message timestamp -> ack of the enriched message ---


def test_the_latency_is_the_time_from_the_input_message_to_the_ack_of_the_output(bus, metrics, clock):
    service = started(bus, metrics, clock)
    publish_ticket(bus, ticket_message("sale_float"), timestamp_ms=clock.ms_ago(5))

    service.step()

    assert metrics.observations(m.STREAM_PUBLISH_LATENCY) == [pytest.approx(5.0)]
    assert metrics.counter_value(m.STREAM_PUBLISH_OVER_LIMIT) == 0


def test_one_observation_per_published_line(bus, metrics, clock):
    service = started(bus, metrics, clock)
    publish_ticket(bus, ticket_message("sale_str_amounts"), timestamp_ms=clock.ms_ago(2))

    service.step()

    assert len(metrics.observations(m.STREAM_PUBLISH_LATENCY)) == 4


def test_a_line_published_after_the_limit_increments_the_over_limit_counter(bus, metrics, clock):
    service = started(bus, metrics, clock)
    publish_ticket(bus, ticket_message("sale_float"), timestamp_ms=clock.ms_ago(59))
    publish_ticket(bus, ticket_with("sale_float", ticket_id="T-LATE"), timestamp_ms=clock.ms_ago(61))

    service.step()

    assert sorted(metrics.observations(m.STREAM_PUBLISH_LATENCY)) == [
        pytest.approx(59.0),
        pytest.approx(61.0),
    ]
    assert metrics.counter_value(m.STREAM_PUBLISH_OVER_LIMIT) == 1


def test_the_latency_includes_the_wait_for_a_late_catalog_row(late_bus, metrics, clock):
    service = started(late_bus, metrics, clock)
    publish_ticket(late_bus, ticket_message("sale_float"), timestamp_ms=clock.ms_ago(0))
    service.step()
    assert metrics.observations(m.STREAM_PUBLISH_LATENCY) == []

    clock.advance(90)
    publish_catalog(late_bus, [r for r in catalog_messages() if json.loads(r)["sku"] == LATE_SKU])
    service.step()

    assert metrics.observations(m.STREAM_PUBLISH_LATENCY) == [pytest.approx(90.0)]
    assert metrics.counter_value(m.STREAM_PUBLISH_OVER_LIMIT) == 1


def test_a_cycle_with_nothing_new_observes_nothing_more(bus, metrics, clock):
    service = started(bus, metrics, clock)
    publish_ticket(bus, ticket_message("sale_float"), timestamp_ms=clock.ms_ago(1))
    service.step()

    service.step()  # nothing new: the reference did not move

    assert len(metrics.observations(m.STREAM_PUBLISH_LATENCY)) == 1


def test_a_message_without_timestamp_is_published_but_not_measured(bus, metrics, clock):
    service = started(bus, metrics, clock)
    publish_ticket(bus, ticket_message("sale_float"), timestamp_ms=0)

    service.step()

    assert metrics.counter_value(m.STREAM_ENRICHED) == 1
    assert metrics.observations(m.STREAM_PUBLISH_LATENCY) == []


# --- the pending queue ---


def test_a_late_dimension_raises_the_pending_gauge_and_resolving_it_lowers_it(late_bus, metrics, clock):
    service = started(late_bus, metrics, clock)
    publish_ticket(late_bus, ticket_message("sale_float"))

    service.step()

    assert metrics.gauge_value(m.STREAM_PENDING_LINES, reason="UNKNOWN_PRODUCT") == 1
    assert metrics.gauge_value(m.STREAM_UNSETTLED_LINES) == 1

    publish_catalog(late_bus, [r for r in catalog_messages() if json.loads(r)["sku"] == LATE_SKU])
    service.step()

    assert metrics.gauge_value(m.STREAM_PENDING_LINES, reason="UNKNOWN_PRODUCT") == 0
    assert metrics.counter_value(m.STREAM_ENRICHED) == 1


def test_the_oldest_pending_line_ages_with_the_clock_and_resets_when_the_queue_empties(
    late_bus, metrics, clock
):
    service = started(late_bus, metrics, clock)
    publish_ticket(late_bus, ticket_message("sale_float"))
    service.step()
    assert metrics.gauge_value(m.STREAM_PENDING_OLDEST_AGE) == 0

    clock.advance(40)
    service.step()
    assert metrics.gauge_value(m.STREAM_PENDING_OLDEST_AGE) == pytest.approx(40)

    publish_catalog(late_bus, [r for r in catalog_messages() if json.loads(r)["sku"] == LATE_SKU])
    service.step()
    assert metrics.gauge_value(m.STREAM_PENDING_OLDEST_AGE) == 0


def test_pending_is_broken_down_by_the_reason_it_waits_for(bus, metrics, clock):
    # An unknown store of a day that is not settled yet may still show up in a snapshot: it is pending.
    source = SpySource(as_of=datetime(2026, 10, 8).date())
    service = make_service(bus, source, metrics=metrics, clock=clock)
    service.start()
    publish_ticket(bus, ticket_with(store_code=UNKNOWN_STORE))

    service.step()

    assert metrics.gauge_value(m.STREAM_PENDING_LINES, reason="UNKNOWN_STORE") == 1
    assert metrics.gauge_value(m.STREAM_PENDING_LINES, reason="UNKNOWN_PRODUCT") == 0
    assert metrics.counter_value(m.STREAM_REJECTED, reason="UNKNOWN_STORE") == 0


# --- freshness ---


def test_a_cycle_that_published_stamps_the_last_publish_time(bus, metrics, clock):
    service = started(bus, metrics, clock)
    service.step()
    assert metrics.gauge_value(m.STREAM_LAST_PUBLISH_TS) is None  # nothing published yet

    publish_ticket(bus, ticket_message("sale_float"))
    clock.advance(10)
    service.step()

    assert metrics.gauge_value(m.STREAM_LAST_PUBLISH_TS) == pytest.approx(clock.now.timestamp())


def test_every_cycle_stamps_its_own_time_so_a_stuck_stream_is_visible(bus, metrics, clock):
    service = started(bus, metrics, clock)
    service.step()
    first = metrics.gauge_value(m.STREAM_LAST_STEP_TS)
    clock.advance(3)
    service.step()

    assert metrics.gauge_value(m.STREAM_LAST_STEP_TS) == pytest.approx(first + 3)


def test_caught_up_is_zero_while_there_is_input_left_and_one_once_it_is_drained(bus, metrics, clock):
    service = started(bus, metrics, clock)
    for _ in range(501):  # one poll returns at most 500
        publish_ticket(bus, ticket_message("heartbeat"))

    service.step()
    assert metrics.gauge_value(m.STREAM_CAUGHT_UP) == 0

    clock.advance(6)  # the broker is asked at most every few seconds
    service.step()
    assert metrics.gauge_value(m.STREAM_CAUGHT_UP) == 1


# --- cardinality ---


def test_no_label_carries_anything_but_a_reason_code(late_bus, metrics, clock):
    sink = InMemoryRejectionSink()
    service = started(late_bus, metrics, clock, rejections=sink)
    for case in ("sale_float", "heartbeat", "malformed_json", "sale_str_amounts"):
        publish_ticket(late_bus, ticket_message(case), timestamp_ms=clock.ms_ago(1))
    service.step()

    assert metrics.label_values() <= {reason.value for reason in RejectReason}


# --- the summary line ---


def summaries(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("summary ")]


def test_a_summary_line_is_logged_every_interval_with_key_value_fields(bus, metrics, clock, caplog):
    service = started(bus, metrics, clock, summary_every_s=30)
    publish_ticket(bus, ticket_message("sale_float"), timestamp_ms=clock.ms_ago(1))
    publish_ticket(bus, ticket_message("heartbeat"))

    with caplog.at_level(logging.INFO, logger="retail.application.enrichment.service"):
        service.step()
        assert summaries(caplog) == []
        clock.advance(31)
        service.step()

    [line] = summaries(caplog)
    fields = dict(part.split("=", 1) for part in line.removeprefix("summary ").split())
    assert fields["enriched"] == "1"
    assert fields["rejected"] == "1"
    assert fields["pending"] == "0"
    assert fields["over_limit"] == "0"
    assert fields["last_publish_age_s"] == "31"
    assert fields["caught_up"] == "1"


def test_the_next_summary_comes_one_interval_later(bus, metrics, clock, caplog):
    service = started(bus, metrics, clock, summary_every_s=30)
    with caplog.at_level(logging.INFO, logger="retail.application.enrichment.service"):
        for _ in range(3):
            clock.advance(31)
            service.step()

    assert len(summaries(caplog)) == 3


def test_a_zero_interval_turns_the_summary_off(bus, metrics, clock, caplog):
    service = started(bus, metrics, clock, summary_every_s=0)
    with caplog.at_level(logging.INFO, logger="retail.application.enrichment.service"):
        clock.advance(3600)
        service.step()

    assert summaries(caplog) == []


def test_the_summary_works_without_any_metrics_backend(bus, clock, caplog):
    service = make_service(bus, SpySource(), clock=clock, summary_every_s=10)
    service.start()
    with caplog.at_level(logging.INFO, logger="retail.application.enrichment.service"):
        clock.advance(11)
        service.step()

    assert len(summaries(caplog)) == 1


# --- no backend: the default ---


def test_the_no_op_backend_accepts_every_call():
    backend = NoOpMetrics()
    backend.inc(m.STREAM_ENRICHED)
    backend.set_gauge(m.STREAM_CAUGHT_UP, 1)
    backend.observe(m.STREAM_PUBLISH_LATENCY, 0.5)
