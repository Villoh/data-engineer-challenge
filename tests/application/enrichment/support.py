"""Builders shared by the enrichment tests: a fixture-backed source, the bus and ticket messages."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import jsonschema

from retail.application.enrichment.reference import ReferenceFeed
from retail.application.enrichment.service import EnrichmentService
from retail.domain.models import StoreRecord
from retail.ports.source import SourceClock, SourceUnavailableError, StoreSnapshot
from tests.fakes.bus import InMemoryBus
from tests.fakes.source import FakeSource
from tests.unit.fixtures import catalog_messages, fx_rates, store_snapshots, ticket_message

TICKETS = "pos-a.tickets"
CATALOG = "catalog.products"
ENRICHED = "sales.enriched"
GROUP = "enrichment"
CATALOG_GROUP = "enrichment-catalog"

SCHEMA = json.loads((Path(__file__).parents[3] / "contracts" / "sales-enriched.schema.json").read_text())

AFTER_EVERYTHING = date(2026, 11, 12)  # every fixture day is published


class FakeTime:
    """A monotonic clock that only moves when the test (or a fake wait) says so."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def daily_snapshots(
    last: date = date(2026, 11, 11), opened: dict[str, date] | None = None
) -> dict[date, StoreSnapshot]:
    """The fixture snapshots repeated on every day, optionally hiding a store before its opening day."""
    recorded = store_snapshots()
    opened = opened or {}
    snapshots: dict[date, StoreSnapshot] = {}
    current: list[StoreRecord] = []
    day = min(recorded)
    while day <= last:
        current = recorded.get(day, current)
        stores = tuple(s for s in current if day >= opened.get(s.store_code, day))
        snapshots[day] = StoreSnapshot(day, stores)
        day += timedelta(days=1)
    return snapshots


class SpySource(FakeSource):
    """FakeSource with the fixture reference data, call records and optional latency or outage."""

    def __init__(
        self,
        as_of: date = AFTER_EVERYTHING,
        *,
        opened: dict[str, date] | None = None,
        time: FakeTime | None = None,
        latency_s: float = 0.0,
    ) -> None:
        super().__init__(as_of, snapshots=daily_snapshots(opened=opened), fx=fx_rates())
        self.clock_calls = 0
        self.snapshot_days: list[date] = []
        self.fx_ranges: list[tuple[date, date]] = []
        self.unavailable = False
        self._time, self._latency_s = time, latency_s

    def _call(self) -> None:
        if self._time is not None:
            self._time.advance(self._latency_s)

    def clock(self) -> SourceClock:
        self.clock_calls += 1
        self._call()
        if self.unavailable:
            raise SourceUnavailableError("source down")
        return super().clock()

    def store_snapshot(self, day: date) -> StoreSnapshot:
        self.snapshot_days.append(day)
        self._call()
        return super().store_snapshot(day)

    def fx_rates(self, start: date, end: date):
        self.fx_ranges.append((start, end))
        self._call()
        return super().fx_rates(start, end)


def make_service(
    bus: InMemoryBus, source: SpySource, time: FakeTime | None = None, **options: Any
) -> EnrichmentService:
    reference = ReferenceFeed(source, now=time or FakeTime())
    return EnrichmentService(
        tickets=bus.consumer([TICKETS], GROUP),
        catalog=bus.consumer([CATALOG], CATALOG_GROUP),
        publisher=bus,
        output=bus,
        reference=reference,
        **options,
    )


def publish_catalog(bus: InMemoryBus, raws: list[str] | None = None) -> None:
    for raw in catalog_messages() if raws is None else raws:
        bus.publish(CATALOG, json.loads(raw)["sku"], raw.encode())


def publish_ticket(bus: InMemoryBus, raw: str | bytes, timestamp_ms: int = 0) -> None:
    bus.publish(TICKETS, "store", raw.encode() if isinstance(raw, str) else raw, timestamp_ms=timestamp_ms)


def ticket_with(case: str = "sale_float", *, sku: str | None = None, **top_level: object) -> str:
    """A fixture ticket with some fields replaced: top-level ones by name, the SKU of every line."""
    document = json.loads(ticket_message(case))
    document.update(top_level)
    if sku is not None:
        for line in document["lines"]:
            line["sku"] = sku
    return json.dumps(document)


def pending(bus: InMemoryBus) -> int:
    """Tickets a restarted service of the group would read again, i.e. not committed."""
    return len(bus.consumer([TICKETS], GROUP).poll())


def assert_conforms(value: bytes | None) -> dict:
    """The decoded message, after checking it against the published JSON Schema."""
    assert value is not None
    document = json.loads(value, parse_float=Decimal)
    jsonschema.validate(document, SCHEMA)
    # The schema's date-time format is not enforced by the validator: ISO, UTC, with a Z.
    assert document["event_ts"].endswith("Z")
    assert datetime.fromisoformat(document["event_ts"]).utcoffset() == timedelta(0)
    date.fromisoformat(document["business_date"])
    return document


def published(bus: InMemoryBus) -> list[tuple[str, dict]]:
    """Every message of sales.enriched in publish order as (key, document), each one validated."""
    return [(m.key.decode(), assert_conforms(m.value)) for m in bus.messages(ENRICHED) if m.key]


def history(bus: InMemoryBus, field: str) -> dict[str, list]:
    """The successive values of one field per key of sales.enriched."""
    values: dict[str, list] = defaultdict(list)
    for key, document in published(bus):
        values[key].append(document[field])
    return dict(values)
