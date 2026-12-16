"""The stream process: start, loop until told to stop, shut down cleanly."""

import signal
import threading

import pytest

from retail.application.enrichment.reference import ReferenceFeed
from retail.application.enrichment.service import EnrichmentService
from retail.ports.events import PublishError
from retail.presentation.stream import serve, terminate_on_sigterm
from tests.application.enrichment.support import (
    CATALOG,
    CATALOG_GROUP,
    ENRICHED,
    GROUP,
    TICKETS,
    FakeTime,
    SpySource,
    pending,
    publish_catalog,
    publish_ticket,
)
from tests.fakes.bus import InMemoryBus
from tests.unit.fixtures import ticket_message


class WatchedStream:
    """Stream wrapper that records close() and can raise a stop request once it returned messages."""

    def __init__(self, inner, stop: threading.Event | None = None) -> None:
        self._inner, self._stop = inner, stop
        self.closed = False

    def poll(self, max_messages=500, timeout_s=1.0):
        messages = self._inner.poll(max_messages, timeout_s)
        if messages and self._stop is not None:
            self._stop.set()  # like a SIGTERM arriving in the middle of a cycle
        return messages

    def commit(self):
        self._inner.commit()

    def caught_up(self):
        return self._inner.caught_up()

    def close(self):
        self.closed = True
        self._inner.close()


def build(bus: InMemoryBus, stop: threading.Event | None = None):
    tickets = WatchedStream(bus.consumer([TICKETS], GROUP), stop)
    catalog = WatchedStream(bus.consumer([CATALOG], CATALOG_GROUP))
    service = EnrichmentService(
        tickets=tickets, catalog=catalog, publisher=bus, reference=ReferenceFeed(SpySource(), now=FakeTime())
    )
    return service, tickets, catalog


def test_a_stop_request_lets_the_current_cycle_finish_then_closes_both_streams():
    bus = InMemoryBus()
    publish_catalog(bus)
    publish_ticket(bus, ticket_message("sale_float"))
    stop = threading.Event()
    service, tickets, catalog = build(bus, stop)

    assert serve(service, stop) == 0

    assert len(bus.messages(ENRICHED)) == 1  # published ...
    assert pending(bus) == 0  # ... and committed, not abandoned halfway
    assert tickets.closed and catalog.closed


def test_a_failure_closes_the_streams_and_reaches_the_supervisor():
    bus = InMemoryBus()
    publish_catalog(bus)
    publish_ticket(bus, ticket_message("sale_float"))
    bus.fail_flush = True
    service, tickets, catalog = build(bus)

    with pytest.raises(PublishError):
        serve(service, threading.Event())

    assert tickets.closed and catalog.closed
    assert pending(bus) == 1  # the restart reads it again


def test_sigterm_sets_the_stop_event_and_the_previous_handler_comes_back():
    stop = threading.Event()
    before = signal.getsignal(signal.SIGTERM)

    with terminate_on_sigterm(stop):
        signal.raise_signal(signal.SIGTERM)
        assert stop.is_set()

    assert signal.getsignal(signal.SIGTERM) is before
