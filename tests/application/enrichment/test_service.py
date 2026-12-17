"""The enrichment loop: tickets in, sales.enriched out, with the source, the catalog and the bus faked."""

import json
import logging
from datetime import date
from decimal import Decimal

import pytest

from retail.application.enrichment.reference import ReferenceFeed
from retail.application.enrichment.service import EnrichmentService
from retail.domain.models import RejectReason
from retail.domain.tickets import parse_ticket
from retail.domain.versioning import latest_versions
from retail.ports.events import EventStream, Message, PublishError
from tests.application.enrichment.support import (
    CATALOG,
    CATALOG_GROUP,
    ENRICHED,
    GROUP,
    TICKETS,
    FakeTime,
    SpySource,
    assert_conforms,
    history,
    make_service,
    pending,
    publish_catalog,
    publish_ticket,
    published,
    ticket_with,
)
from tests.fakes.bus import InMemoryBus
from tests.unit.fixtures import catalog_messages, ticket_cases, ticket_message, ticket_messages

SALE_KEY = "ES-VGO-001-20261007-00062-1"


@pytest.fixture
def bus() -> InMemoryBus:
    bus = InMemoryBus()
    publish_catalog(bus)
    return bus


def started(bus: InMemoryBus, source: SpySource | None = None, time: FakeTime | None = None):
    service = make_service(bus, source or SpySource(), time)
    service.start()
    return service


# --- what is published ---


def test_a_sale_is_published_enriched_under_its_line_key(bus):
    service = started(bus)
    publish_ticket(bus, ticket_message("sale_float"))

    service.step()

    [(key, document)] = published(bus)
    assert key == SALE_KEY
    assert (document["region"], document["family"]) == ("IBERIA-NORTE", "CAMISAS")
    assert (document["list_price_eur"], document["net_amount_eur"]) == (Decimal("37.95"), Decimal("62.73"))
    assert document["event_ts"] == "2026-10-07T16:27:51Z"
    assert service.published == 1


def test_every_dirty_fixture_case_ends_as_one_valid_message_per_line_or_a_counted_rejection(bus):
    service = started(bus)
    raws = [raw for case in ticket_cases() for raw in ticket_messages(case)]
    for raw in raws:
        publish_ticket(bus, raw)

    service.step()

    parsed = [parse_ticket(raw) for raw in raws]
    lines = latest_versions(line for result in parsed if isinstance(result, list) for line in result)
    assert set(bus.latest_by_key(ENRICHED)) == {f"{line.ticket_id}-{line.line_no}" for line in lines}
    assert all(assert_conforms(value) for value in bus.latest_by_key(ENRICHED).values())
    assert service.rejected == {RejectReason.MALFORMED_JSON: 1, RejectReason.NOT_A_TICKET: 1}


def test_a_qty_zero_line_is_not_published(bus):
    service = started(bus)
    publish_ticket(bus, ticket_message("sale_qty_zero"))
    service.step()
    assert all(document["quantity"] > 0 for _, document in published(bus))


# --- versions and duplicates ---


def test_a_correction_republishes_the_same_key_with_the_new_amount(bus):
    service = started(bus)
    v1, v2 = ticket_messages("correction_v2")

    publish_ticket(bus, v1)
    service.step()
    publish_ticket(bus, v2)
    service.step()

    assert history(bus, "net_amount_local") == {
        "MX-MEX-002-20261001-00053-1": [Decimal("619.91"), Decimal("688.79")]
    }


def test_a_redelivery_of_the_same_version_never_changes_the_output_even_across_cycles(bus):
    service = started(bus)
    first, again = ticket_messages("redelivery_same_version")

    publish_ticket(bus, first)
    service.step()
    publish_ticket(bus, again)
    service.step()

    # The second export is later, so the tie-break makes it the latest: it may be published again,
    # but with the very same value.
    assert [len(set(values)) for values in history(bus, "net_amount_local").values()] == [1]


# --- rejections ---


def test_unusable_messages_are_counted_and_logged_with_reason_and_position_and_the_batch_goes_on(bus, caplog):
    service = started(bus)
    publish_ticket(bus, ticket_message("sale_float"))
    publish_ticket(bus, ticket_message("heartbeat"))
    publish_ticket(bus, ticket_message("malformed_json"))

    with caplog.at_level(logging.WARNING):
        service.step()

    assert [key for key, _ in published(bus)] == [SALE_KEY]
    assert service.rejected == {RejectReason.NOT_A_TICKET: 1, RejectReason.MALFORMED_JSON: 1}
    logged = [record.getMessage() for record in caplog.records]
    assert any("NOT_A_TICKET" in m and "pos-a.tickets:0:1" in m for m in logged)
    assert any("MALFORMED_JSON" in m and "pos-a.tickets:0:2" in m for m in logged)
    assert pending(bus) == 0  # rejected messages are consumed, not retried forever


# --- a sale is never dropped for a catalog row that arrives late ---


def catalog_without(sku: str) -> list[str]:
    return [raw for raw in catalog_messages() if json.loads(raw)["sku"] != sku]


def catalog_of(sku: str) -> list[str]:
    return [raw for raw in catalog_messages() if json.loads(raw)["sku"] == sku]


LATE_SKU = "723088-802-S"  # the SKU of the sale_float ticket


@pytest.fixture
def late_bus() -> InMemoryBus:
    """A bus whose catalog lacks LATE_SKU: its insert is published after the sale, as in the real source."""
    bus = InMemoryBus()
    publish_catalog(bus, catalog_without(LATE_SKU))
    return bus


def what_the_view_has() -> dict:
    """The enriched line when the whole catalog is known: what the SQL side, which rebuilds, produces."""
    bus = InMemoryBus()
    publish_catalog(bus)
    service = started(bus)
    publish_ticket(bus, ticket_message("sale_float"))
    service.step()
    [(_, document)] = published(bus)
    return document


def test_a_ticket_whose_sku_has_no_catalog_row_yet_waits_instead_of_being_rejected(late_bus, caplog):
    service = started(late_bus)
    publish_ticket(late_bus, ticket_message("sale_float"))

    with caplog.at_level(logging.WARNING):
        service.step()

    assert published(late_bus) == []
    assert service.rejected == {}
    assert service.waiting_for_product == 1
    assert pending(late_bus) == 1  # not committed past a line that is still owed
    logged = [r.getMessage() for r in caplog.records]
    assert any("product" in m and "lines=1" in m for m in logged)


def test_the_line_is_published_once_its_catalog_insert_arrives_several_cycles_later(late_bus):
    service = started(late_bus)
    publish_ticket(late_bus, ticket_message("sale_float"))
    for _ in range(3):
        service.step()
    assert published(late_bus) == []

    publish_catalog(late_bus, catalog_of(LATE_SKU))
    service.step()
    service.step()

    [(key, document)] = published(late_bus)
    assert key == SALE_KEY
    assert document == what_the_view_has()
    assert service.waiting_for_product == 0
    assert pending(late_bus) == 0


# --- commit and restart ---


def test_nothing_is_committed_when_the_flush_fails(bus):
    service = started(bus)
    publish_ticket(bus, ticket_message("sale_float"))
    bus.fail_flush = True

    with pytest.raises(PublishError):
        service.step()

    assert pending(bus) == 1


def test_a_restart_replays_only_from_the_oldest_line_that_may_still_change(bus):
    # Committing nothing while any line was unsettled made every restart replay the whole topic.
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 9))
    service = started(bus, source, time)
    publish_ticket(bus, ticket_message("sale_float"))  # sold on 10-07: settled
    publish_ticket(bus, ticket_with(ticket_id="RECENT-1", ts="2026-10-08T12:00:00Z"))  # its day may change
    publish_ticket(bus, ticket_with(ticket_id="AFTER-1"))  # settled, read after the recent one

    service.step()

    assert len(published(bus)) == 3
    assert pending(bus) == 2  # a restart reads again from the recent line on, nothing before it

    source.as_of = date(2026, 10, 10)
    time.advance(5)
    service.step()

    assert pending(bus) == 0  # it settled: the commit moves on


class CountingPolls(EventStream):
    def __init__(self, inner: EventStream) -> None:
        self._inner, self.polls = inner, 0

    def poll(self, max_messages=500, timeout_s=1.0):
        self.polls += 1
        return self._inner.poll(max_messages, timeout_s)

    def commit(self, keep=()):
        self._inner.commit(keep)

    def caught_up(self):
        return self._inner.caught_up()

    def close(self):
        self._inner.close()


def test_an_idle_stream_still_polls_every_consumer_on_every_cycle(bus):
    # librdkafka evicts a consumer that is not polled within max.poll.interval.ms (5 min by default) and
    # fails its next poll; the clock of the source can stay still for longer than that.
    tickets = CountingPolls(bus.consumer([TICKETS], GROUP))
    catalog = CountingPolls(bus.consumer([CATALOG], CATALOG_GROUP))
    service = EnrichmentService(
        tickets=tickets,
        catalog=catalog,
        publisher=bus,
        output=bus,
        reference=ReferenceFeed(SpySource(), now=FakeTime()),
    )
    service.start()
    tickets.polls = catalog.polls = 0

    for _ in range(3):
        service.step()

    assert tickets.polls >= 3
    assert catalog.polls >= 3


def test_a_restart_before_the_commit_does_not_publish_again_what_the_topic_already_holds(bus):
    # The flush failed after the message had reached the topic: the replay finds the same value there.
    publish_ticket(bus, ticket_message("sale_float"))
    crashed = started(bus)
    bus.fail_flush = True
    with pytest.raises(PublishError):
        crashed.step()
    bus.fail_flush = False

    restarted = started(bus)
    restarted.step()

    assert [m.key for m in bus.messages(ENRICHED)] == [SALE_KEY.encode()]
    assert pending(bus) == 0


@pytest.mark.parametrize("foreign_key", [b"T-\xc2\xb2", b"\xff\xfe-1", b"no-dash", None])
def test_a_foreign_message_in_the_output_topic_does_not_stop_the_start(bus, foreign_key):
    # Someone else wrote to sales.enriched: restoring state skips what it cannot read, like any bad input.
    log = bus._log.setdefault(ENRICHED, [])
    log.append(Message(ENRICHED, 0, len(log), foreign_key, b"{}"))
    publish_ticket(bus, ticket_message("sale_float"))

    restarted = started(bus)
    restarted.step()

    assert SALE_KEY.encode() in [m.key for m in bus.messages(ENRICHED)]


def test_an_older_version_redelivered_after_a_committed_correction_never_wins_after_a_restart(bus):
    # The correction was settled and committed; the commit point fell between it and a redelivery of the
    # first version. A restarted process must still know that the line is at version 2.
    v1, v2 = ticket_messages("correction_v2")
    service = started(bus)
    publish_ticket(bus, v1)
    service.step()
    publish_ticket(bus, v2)
    service.step()
    publish_ticket(bus, v1)  # redelivered, older exported_at

    restarted = started(bus)
    assert len(bus.messages(ENRICHED)) == 2  # starting publishes nothing
    restarted.step()

    assert history(bus, "net_amount_local") == {
        "MX-MEX-002-20261001-00053-1": [Decimal("619.91"), Decimal("688.79")]
    }


# --- the catalog is applied before the tickets ---


def test_a_catalog_insert_published_with_its_ticket_is_applied_before_the_ticket(bus):
    # The source publishes the catalog first and flushes it, so by the time a ticket can be read its
    # catalog events are on the topic. The service must have them in memory before it enriches.
    sku = "723088-802-S"
    late = [raw for raw in catalog_messages() if json.loads(raw)["sku"] == sku]
    early_bus = InMemoryBus()
    publish_catalog(early_bus, [raw for raw in catalog_messages() if json.loads(raw)["sku"] != sku])
    service = started(early_bus)

    publish_catalog(early_bus, late)
    publish_ticket(early_bus, ticket_message("sale_float"))
    service.step()

    [(_, document)] = published(early_bus)
    assert (document["family"], document["list_price_eur"]) == ("CAMISAS", Decimal("37.95"))
    assert service.rejected == {}


# --- days the source has not published yet ---


def test_a_line_of_a_day_without_reference_data_yet_is_published_provisionally_and_corrected_later(bus):
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 19))
    service = started(bus, source, time)
    publish_ticket(bus, ticket_message("region_change_after"))  # ES-BCN-001 changes region on 10-19

    service.step()

    assert set(map(tuple, history(bus, "region").values())) == {("IBERIA-NORTE",)}
    assert pending(bus) == 1  # not committed: a restart must compute it again with the newer data

    source.as_of = date(2026, 10, 21)
    time.advance(5)
    service.step()

    assert set(map(tuple, history(bus, "region").values())) == {("IBERIA-NORTE", "IBERIA-ESTE")}
    assert pending(bus) == 0


def test_a_provisional_line_is_corrected_after_a_restart_even_though_its_version_is_restored(bus):
    # Restoring state from the topic must not make the same version look handled: the line was published
    # with the data of that day and has to be computed again once the reference data moved.
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 19))
    first = started(bus, source, time)
    publish_ticket(bus, ticket_message("region_change_after"))
    first.step()

    source.as_of = date(2026, 10, 21)
    restarted = started(bus, source, time)
    restarted.step()

    assert set(map(tuple, history(bus, "region").values())) == {("IBERIA-NORTE", "IBERIA-ESTE")}


def test_a_store_not_in_any_snapshot_yet_waits_instead_of_being_rejected(bus):
    time = FakeTime()
    source = SpySource(as_of=date(2026, 10, 18), opened={"ES-BCN-001": date(2026, 10, 18)})
    service = started(bus, source, time)
    publish_ticket(bus, ticket_message("region_change_before"))  # the store's first day, in the data

    service.step()

    assert published(bus) == []
    assert service.rejected == {}
    assert pending(bus) == 1

    source.as_of = date(2026, 10, 21)
    time.advance(5)
    service.step()

    assert len(published(bus)) == 4
    assert service.rejected == {}
    assert pending(bus) == 0


def test_a_store_that_is_still_unknown_once_the_day_is_published_is_rejected_for_good(bus, caplog):
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 8))
    service = started(bus, source, time)
    publish_ticket(bus, ticket_with(store_code="XX-XXX-999"))  # sold on 10-07

    service.step()
    assert service.rejected == {}

    source.as_of = date(2026, 10, 9)
    time.advance(5)
    with caplog.at_level(logging.WARNING):
        service.step()
        service.step()

    assert service.rejected == {RejectReason.UNKNOWN_STORE: 1}
    assert sum("UNKNOWN_STORE" in r.getMessage() for r in caplog.records) == 1
    assert published(bus) == []
    assert pending(bus) == 0


# --- latency ---


class IdleWait:
    """Stream wrapper: an empty poll lets `timeout_s` of fake time pass, like a real blocking poll."""

    def __init__(self, inner, time: FakeTime) -> None:
        self._inner, self._time = inner, time

    def poll(self, max_messages=500, timeout_s=1.0):
        messages = self._inner.poll(max_messages, timeout_s)
        if not messages:
            self._time.advance(timeout_s)
        return messages

    def commit(self, keep=()):
        self._inner.commit(keep)

    def caught_up(self):
        return self._inner.caught_up()

    def close(self):
        self._inner.close()


def test_a_ticket_published_while_the_stream_idles_is_enriched_within_the_latency_budget(bus):
    time = FakeTime()
    source = SpySource(as_of=date(2026, 10, 8), time=time, latency_s=0.12)  # every HTTP call costs 120 ms
    service = EnrichmentService(
        tickets=IdleWait(bus.consumer([TICKETS], GROUP), time),
        catalog=bus.consumer([CATALOG], CATALOG_GROUP),
        publisher=bus,
        output=bus,
        reference=ReferenceFeed(source, now=time),
    )
    service.start()
    for _ in range(30):  # half a minute without traffic
        service.step()

    source.as_of = date(2026, 10, 9)  # the day moves at the moment the ticket appears
    published_at = time()
    publish_ticket(bus, ticket_message("sale_float"))
    for _ in range(20):
        if bus.messages(ENRICHED):
            break
        service.step()

    assert bus.messages(ENRICHED)
    assert time() - published_at < 10


def test_a_line_that_does_not_fit_in_the_bounded_waiting_set_is_logged_and_recovered_by_a_restart(
    late_bus, caplog
):
    service = make_service(late_bus, SpySource(), max_unsettled=1)
    service.start()
    publish_ticket(late_bus, ticket_message("sale_float"))
    publish_ticket(late_bus, ticket_with(ticket_id="OTHER-1"))  # same unknown SKU, another ticket

    with caplog.at_level(logging.WARNING):
        service.step()
    assert service.waiting_for_product == 1
    assert any("full" in r.getMessage() for r in caplog.records)

    publish_catalog(late_bus, catalog_of(LATE_SKU))
    service.step()
    assert len(published(late_bus)) == 1  # the tracked one only
    assert pending(late_bus) == 2  # so the offsets do not move past the untracked one

    started(late_bus).step()  # the restart replays both

    assert set(late_bus.latest_by_key(ENRICHED)) == {SALE_KEY, "OTHER-1-1"}
    assert pending(late_bus) == 0


def test_an_older_version_arriving_after_the_correction_is_ignored(bus):
    service = started(bus)
    v1, v2 = ticket_messages("correction_v2")

    publish_ticket(bus, v2)
    service.step()
    publish_ticket(bus, v1)
    service.step()

    assert history(bus, "net_amount_local") == {"MX-MEX-002-20261001-00053-1": [Decimal("688.79")]}
