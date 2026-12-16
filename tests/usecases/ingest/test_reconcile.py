"""The reconciliation use case: gold view against the sales.enriched topic and the source control totals.

World: the clock is on Oct 21, so Oct 1..20 are published and days after Oct 15 are still settling.
ES-VGO-001 is a pos-a store (its lines are on the topic), GB-LON-001 a pos-b store (view only).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from retail.application.enrichment.message import encode_enriched
from retail.application.ingest.reconcile import format_report, reconcile
from retail.domain.models import Channel, ControlTotal, EnrichedLine, LineType, StoreRecord
from retail.ports.source import StoreSnapshot
from retail.ports.warehouse import SalesLineReader
from tests.fakes.bus import InMemoryBus
from tests.fakes.source import FakeSource

AS_OF = date(2026, 10, 21)
TOPIC = "sales.enriched"
POS_A, POS_B = "ES-VGO-001", "GB-LON-001"


def day(n: int) -> date:
    return date(2026, 10, n)


def line(ticket: str, business_date: date, *, store: str = POS_A, qty: int = 1, net: str = "10.00", **over):
    base = EnrichedLine(
        ticket_id=ticket,
        line_no=1,
        line_type=LineType.SALE,
        business_date=business_date,
        store_code=store,
        region="IBERIA",
        sku="SKU-1",
        family="VESTIDOS",
        list_price_eur=Decimal("12.00"),
        channel=Channel.STORE,
        quantity=qty,
        net_amount_local=Decimal(net),
        currency="GBP" if store == POS_B else "EUR",
        net_amount_eur=Decimal(net),
        event_ts=datetime(2026, 10, 10, 12, 0, tzinfo=UTC),
    )
    return replace(base, **over)


def total(store: str, business_date: date, *, tickets=1, units=1, net="10.00") -> ControlTotal:
    currency = "GBP" if store == POS_B else "EUR"
    return ControlTotal(store, business_date, currency, tickets, units, Decimal(net), 0, Decimal("0.00"))


def store(code: str, pos: str) -> StoreRecord:
    return StoreRecord(
        code, code, code[:2], "X", "EUR", "Europe/Madrid", pos, "R", "STANDARD", date(2025, 1, 1)
    )


class FakeReader(SalesLineReader):
    def __init__(self, lines) -> None:
        self.lines = list(lines)

    def sales_lines(self):
        return iter(self.lines)

    def close(self) -> None:
        pass


class WatchedStream:
    """The bus consumer, noting whether anyone committed (a reconciliation is read-only)."""

    def __init__(self, inner) -> None:
        self._inner, self.commits = inner, 0

    def commit(self) -> None:
        self.commits += 1

    def __getattr__(self, name):
        return getattr(self._inner, name)


class World:
    def __init__(self, view, topic, totals, raw_topic=()) -> None:
        self.bus = InMemoryBus()
        for message in topic:
            self.bus.publish(TOPIC, message.key, encode_enriched(message))
        for key, value in raw_topic:
            self.bus.publish(TOPIC, key, value)
        self.stream = WatchedStream(self.bus.consumer([TOPIC], "reconcile-test"))
        self.reader = FakeReader(view)
        snapshot = StoreSnapshot(day(20), (store(POS_A, "pos-a"), store(POS_B, "pos-b")))
        by_day: dict[date, list[ControlTotal]] = {}
        for t in totals:
            by_day.setdefault(t.business_date, []).append(t)
        self.source = FakeSource(AS_OF, snapshots={day(20): snapshot}, control_totals=by_day)

    def run(self, **kwargs):
        return reconcile(sales_lines=self.reader, topic=self.stream, source=self.source, **kwargs)


@pytest.fixture
def consistent() -> World:
    pos_a, pos_b = line("A-1", day(10)), line("B-1", day(10), store=POS_B, net="7.00")
    return World(
        view=[pos_a, pos_b],
        topic=[pos_a],
        totals=[total(POS_A, day(10)), total(POS_B, day(10), net="7.00")],
    )


# --- agreement -----------------------------------------------------------------------------------


def test_everything_in_agreement_is_ok_and_counted(consistent):
    report = consistent.run()

    assert report.ok
    assert (report.view_lines, report.pos_a_lines, report.topic_lines) == (2, 1, 1)
    assert report.days_checked == 1  # the days the source has totals for
    assert report.line_diff.is_empty and not report.discrepancies and not report.settling


def test_pos_b_lines_are_not_expected_on_the_topic(consistent):
    report = consistent.run()

    assert report.line_diff.only_in_view == ()


def test_the_last_message_of_a_key_wins():
    final = line("A-1", day(10))
    stale = replace(final, net_amount_local=Decimal("9.99"), net_amount_eur=Decimal("9.99"))
    world = World(view=[final], topic=[stale, final], totals=[total(POS_A, day(10))])

    report = world.run()

    assert report.ok
    assert report.topic_lines == 1
    assert report.topic_messages == 2


def test_amounts_are_read_from_the_topic_as_exact_decimals():
    exact = line("A-1", day(10), net="62.73", list_price_eur=Decimal("37.95"))
    world = World(view=[exact], topic=[exact], totals=[total(POS_A, day(10), net="62.73")])

    assert world.run().ok


def test_messages_that_are_not_a_line_are_counted_and_ignored(consistent):
    world = World(
        view=consistent.reader.lines,
        topic=[line("A-1", day(10))],
        totals=[total(POS_A, day(10)), total(POS_B, day(10), net="7.00")],
        raw_topic=[("K", b'{"ticket_id": "truncated'), ("H", b'{"type":"HEARTBEAT"}')],
    )

    report = world.run()

    assert report.ok
    assert report.unreadable == 2


def test_the_topic_is_only_read_never_committed(consistent):
    consistent.run()

    assert consistent.stream.commits == 0


# --- lines ---------------------------------------------------------------------------------------


def test_lines_on_one_side_only_or_with_other_values_fail_on_settled_days():
    both = line("A-1", day(10))
    world = World(
        view=[both, line("A-2", day(10)), replace(line("A-3", day(11)), family="ABRIGOS")],
        topic=[both, line("A-4", day(10)), line("A-3", day(11))],
        totals=[],
    )

    report = world.run()

    assert not report.ok
    assert report.line_diff.only_in_view == ("A-2-1",)
    assert report.line_diff.only_in_topic == ("A-4-1",)
    assert [(m.key, m.field) for m in report.line_diff.mismatches] == [("A-3-1", "family")]
    assert report.settling_line_diff.is_empty


def test_line_differences_on_settling_days_are_reported_apart_and_do_not_fail():
    world = World(view=[line("A-1", day(18))], topic=[line("A-2", day(18))], totals=[])

    report = world.run()

    assert report.ok
    assert report.line_diff.is_empty
    assert report.settling_line_diff.only_in_view == ("A-1-1",)
    assert report.settling_line_diff.only_in_topic == ("A-2-1",)


# --- control totals ------------------------------------------------------------------------------


def test_a_total_that_differs_on_a_settled_day_fails():
    world = World(
        view=[line("A-1", day(10))], topic=[line("A-1", day(10))], totals=[total(POS_A, day(10), net="12.00")]
    )

    report = world.run()

    assert not report.ok
    (found,) = report.discrepancies
    assert (found.store_code, found.business_date, found.field) == (POS_A, day(10), "sales_net_local")
    assert (found.expected, found.actual) == (Decimal("12.00"), Decimal("10.00"))
    assert not report.settling


def test_a_total_that_differs_on_a_settling_day_is_only_settling():
    world = World(
        view=[line("A-1", day(18))], topic=[line("A-1", day(18))], totals=[total(POS_A, day(18), tickets=2)]
    )

    report = world.run()

    assert report.ok
    assert not report.discrepancies
    assert [(d.business_date, d.field) for d in report.settling] == [(day(18), "tickets")]


def test_the_last_settled_day_is_the_clock_minus_six_days():
    lagging = [total(POS_A, day(15), units=5), total(POS_A, day(16), units=5)]
    world = World(view=[line("A-1", day(15)), line("A-2", day(16))], topic=[], totals=lagging)

    report = world.run()

    assert [d.business_date for d in report.discrepancies] == [day(15)]
    assert [d.business_date for d in report.settling] == [day(16)]
    assert report.settled_until == day(15)


def test_the_settling_window_can_be_changed():
    world = World(
        view=[line("A-1", day(18))], topic=[line("A-1", day(18))], totals=[total(POS_A, day(18), units=5)]
    )

    assert world.run(settle_days=1).ok is False  # only the 20th is still settling


# --- the report ----------------------------------------------------------------------------------


def test_the_report_text_has_the_counts_the_groups_and_the_verdict():
    world = World(
        view=[line("A-1", day(10)), line("A-2", day(18))],
        topic=[line("A-1", day(10)), line("A-9", day(18))],
        totals=[total(POS_A, day(10), net="12.00"), total(POS_A, day(18), tickets=3)],
    )

    text = format_report(world.run())

    assert "view lines: 2" in text
    assert "topic lines: 2" in text
    assert "settled days" in text
    assert "settling days (after 2026-10-15)" in text
    assert "sales_net_local" in text  # a settled discrepancy
    assert "tickets" in text  # a settling one
    assert "lines only in view: 1" in text
    assert text.rstrip().endswith("RESULT: FAILED")


def test_the_report_of_an_agreeing_run_says_ok(consistent):
    assert format_report(consistent.run()).rstrip().endswith("RESULT: OK")
