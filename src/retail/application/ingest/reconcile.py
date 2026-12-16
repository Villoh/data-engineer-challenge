"""Read-only final check: the gold view against the sales.enriched topic and the source control totals.

Late lines are normal: about 2 % of the lines reach the source a few days after their business day, so a
recent day cannot match yet. Days within `settle_days` of the source clock are reported as settling and
do not fail the check.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from retail.domain.models import Channel, ControlTotal, EnrichedLine, LineType
from retail.domain.reconcile import (
    Discrepancy,
    LineDiff,
    control_totals_from_lines,
    diff_control_totals,
    diff_lines,
    format_discrepancies,
    format_line_diff,
)
from retail.ports.events import EventStream
from retail.ports.source import NotPublishedError, SourceClient
from retail.ports.warehouse import SalesLineReader

POS_A = "pos-a"  # the only system whose lines go through Kafka, so the only one on the topic
BATCH = 10_000


@dataclass(frozen=True, slots=True)
class ReconcileReport:
    view_lines: int
    pos_a_lines: int  # view lines of pos-a stores, the ones the topic must have
    topic_messages: int
    topic_lines: int  # distinct keys
    unreadable: int  # messages that are not a sales.enriched line
    days_checked: int  # days the source published control totals for
    settled_until: date
    line_diff: LineDiff  # settled days
    settling_line_diff: LineDiff
    discrepancies: tuple[Discrepancy, ...]  # settled days
    settling: tuple[Discrepancy, ...]

    @property
    def ok(self) -> bool:
        return self.line_diff.is_empty and not self.discrepancies


def reconcile(
    *, sales_lines: SalesLineReader, topic: EventStream, source: SourceClient, settle_days: int = 6
) -> ReconcileReport:
    clock = source.clock()
    settled_until = clock.as_of - timedelta(days=settle_days)
    view = list(sales_lines.sales_lines())
    # shortcut: a store is judged by its pos system in the newest snapshot; one that changed system or
    # closed in between is misjudged. Upgrade by reading the system per business day.
    snapshot = source.store_snapshot(clock.as_of - timedelta(days=1))
    other_systems = {s.store_code for s in snapshot.stores if s.pos_system != POS_A}
    pos_a_view = {line.key: line for line in view if line.store_code not in other_systems}
    messages, unreadable, topic_lines = _read_topic(topic)
    settled_lines, settling_lines = _split_lines(pos_a_view, topic_lines, settled_until)

    expected = _control_totals(source, clock.period_start, clock.as_of - timedelta(days=1))
    days = {t.business_date for t in expected}
    gold = {key: t for key, t in control_totals_from_lines(view).items() if key[1] in days}
    found = diff_control_totals(expected, gold)

    return ReconcileReport(
        view_lines=len(view),
        pos_a_lines=len(pos_a_view),
        topic_messages=messages,
        topic_lines=len(topic_lines),
        unreadable=unreadable,
        days_checked=len(days),
        settled_until=settled_until,
        line_diff=diff_lines(*settled_lines),
        settling_line_diff=diff_lines(*settling_lines),
        discrepancies=tuple(d for d in found if d.business_date <= settled_until),
        settling=tuple(d for d in found if d.business_date > settled_until),
    )


type Lines = dict[str, EnrichedLine]


def _split_lines(
    view: Lines, topic: Lines, settled_until: date
) -> tuple[tuple[Lines, Lines], tuple[Lines, Lines]]:
    """A key whose line is on a settling day on either side is settling, so both sides move together."""
    settling = {
        key
        for key in view.keys() | topic.keys()
        if any(side[key].business_date > settled_until for side in (view, topic) if key in side)
    }

    def part(lines: Lines, keep: bool) -> Lines:
        return {key: line for key, line in lines.items() if (key in settling) == keep}

    return (part(view, False), part(topic, False)), (part(view, True), part(topic, True))


def _control_totals(source: SourceClient, first: date, last: date) -> list[ControlTotal]:
    totals: list[ControlTotal] = []
    for offset in range((last - first).days + 1):
        try:
            totals += source.control_totals(first + timedelta(days=offset))
        except NotPublishedError:
            continue
    return totals


def _read_topic(topic: EventStream) -> tuple[int, int, dict[str, EnrichedLine]]:
    """Every message from the start, the last one of a key winning. Nothing is committed."""
    messages = unreadable = 0
    latest: dict[str, EnrichedLine] = {}
    while True:
        batch = topic.poll(BATCH)
        for message in batch:
            messages += 1
            try:
                line = decode_enriched(message.value or b"")
            except (ValueError, KeyError, TypeError, ArithmeticError):
                unreadable += 1
                continue
            latest[line.key] = line
        if topic.caught_up():
            return messages, unreadable, latest


def decode_enriched(raw: bytes) -> EnrichedLine:
    """The value of a sales.enriched message; amounts are JSON numbers read as exact decimals."""
    body = json.loads(raw, parse_float=Decimal)
    if not isinstance(body, dict):
        raise ValueError("not a JSON object")
    return EnrichedLine(
        ticket_id=body["ticket_id"],
        line_no=int(body["line_no"]),
        line_type=LineType(body["line_type"]),
        business_date=date.fromisoformat(body["business_date"]),
        store_code=body["store_code"],
        region=body["region"],
        sku=body["sku"],
        family=body["family"],
        list_price_eur=Decimal(str(body["list_price_eur"])),
        channel=Channel(body["channel"]),
        quantity=int(body["quantity"]),
        net_amount_local=Decimal(str(body["net_amount_local"])),
        currency=body["currency"],
        net_amount_eur=Decimal(str(body["net_amount_eur"])),
        event_ts=datetime.fromisoformat(body["event_ts"]).astimezone(UTC),
    )


def format_report(report: ReconcileReport) -> str:
    lines = [
        f"view lines: {report.view_lines} (pos-a: {report.pos_a_lines})",
        f"topic lines: {report.topic_lines} "
        f"(messages: {report.topic_messages}, unreadable: {report.unreadable})",
        f"control totals checked for {report.days_checked} days",
        "",
        f"== settled days (up to {report.settled_until})",
        "lines, view against topic:",
        format_line_diff(report.line_diff),
        "control totals, gold against source:",
        format_discrepancies(report.discrepancies),
        "",
        f"== settling days (after {report.settled_until}): late lines are expected, not a failure",
        "lines, view against topic:",
        format_line_diff(report.settling_line_diff),
        "control totals, gold against source:",
        format_discrepancies(report.settling),
        "",
        f"RESULT: {'OK' if report.ok else 'FAILED'}",
    ]
    return "\n".join(lines) + "\n"
