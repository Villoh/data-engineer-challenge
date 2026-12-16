"""Access to tests/fixtures and small builders shared by the domain unit tests."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from retail.domain.models import (
    Channel,
    EnrichedLine,
    FxRate,
    LineType,
    ProductAttrs,
    ProductChange,
    StoreRecord,
    TicketLine,
)
from retail.ports.source import ControlTotal

FIXTURES = Path(__file__).parents[1] / "fixtures"


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def ticket_cases() -> list[str]:
    """Every distinct case name in pos_a/tickets.jsonl, in file order."""
    return list(dict.fromkeys(m["case"] for m in _jsonl(FIXTURES / "pos_a" / "tickets.jsonl")))


def ticket_messages(case: str) -> list[str]:
    """The raw Kafka values (JSON text) published for a fixture case."""
    return [m["value"] for m in _jsonl(FIXTURES / "pos_a" / "tickets.jsonl") if m["case"] == case]


def ticket_message(case: str) -> str:
    (value,) = ticket_messages(case)
    return value


def fx_rates() -> list[FxRate]:
    days = json.loads((FIXTURES / "fx_rates.json").read_text())
    return [
        FxRate(date.fromisoformat(day["date"]), currency, Decimal(rate))
        for day in days
        for currency, rate in day["rates"].items()
    ]


def store_timezone(store_code: str) -> str:
    """IANA timezone of a store; it never changes across the fixture snapshots."""
    snapshot = json.loads((FIXTURES / "stores" / "2026-10-01.json").read_text())
    return next(s["timezone"] for s in snapshot if s["store_code"] == store_code)


def store_record_from(raw: dict) -> StoreRecord:
    return StoreRecord(**{**raw, "opened_on": date.fromisoformat(raw["opened_on"])})


def store_snapshots() -> dict[date, list[StoreRecord]]:
    """The daily store snapshots of tests/fixtures/stores, keyed by day."""
    return {
        date.fromisoformat(path.stem): [store_record_from(s) for s in json.loads(path.read_text())]
        for path in sorted((FIXTURES / "stores").glob("*.json"))
    }


def make_store(**overrides: object) -> StoreRecord:
    base = StoreRecord(
        store_code="ES-MAD-001",
        name="Mad 1",
        country_code="ES",
        city="MAD",
        currency="EUR",
        timezone="Europe/Madrid",
        pos_system="pos-a",
        region="IBERIA-CENTRO",
        format="STANDARD",
        opened_on=date(2025, 8, 1),
    )
    return replace(base, **overrides)


def catalog_messages() -> list[str]:
    """Raw catalog.products values in publish order, redeliveries included."""
    return [m["value"] for m in _jsonl(FIXTURES / "catalog" / "changes.jsonl")]


def make_attrs(**overrides: object) -> ProductAttrs:
    base = ProductAttrs(
        sku="111111-800-M",
        model_code="111111",
        model_name="CAMISA",
        family="CAMISAS",
        section="MUJER",
        color_code="800",
        color_name="NEGRO",
        size="M",
        season="OI",
        list_price_eur=Decimal("20.00"),
        status="ACTIVE",
    )
    return replace(base, **overrides)


def make_change(
    seq: int, op: str, changed_at: datetime, sku: str = "111111-800-M", **attrs: object
) -> ProductChange:
    after = None if op == "D" else make_attrs(sku=sku, **attrs)
    return ProductChange(seq=seq, op=op, changed_at=changed_at, sku=sku, after=after)


def make_enriched(**overrides: object) -> EnrichedLine:
    base = EnrichedLine(
        ticket_id="T-1",
        line_no=1,
        line_type=LineType.SALE,
        business_date=date(2026, 10, 1),
        store_code="ES-MAD-001",
        region="IBERIA-CENTRO",
        sku="111111-800-M",
        family="CAMISAS",
        list_price_eur=Decimal("20.00"),
        channel=Channel.STORE,
        quantity=1,
        net_amount_local=Decimal("16.53"),
        currency="EUR",
        net_amount_eur=Decimal("16.53"),
        event_ts=datetime(2026, 10, 1, 12, 0, tzinfo=UTC),
    )
    return replace(base, **overrides)


def make_total(**overrides: object) -> ControlTotal:
    base = ControlTotal(
        store_code="ES-MAD-001",
        business_date=date(2026, 10, 1),
        currency="EUR",
        tickets=2,
        sales_units=3,
        sales_net=Decimal("50.00"),
        returns_units=1,
        returns_net=Decimal("10.00"),
    )
    return replace(base, **overrides)


def make_line(**overrides: object) -> TicketLine:
    base = TicketLine(
        ticket_id="T-1",
        line_no=1,
        line_type=LineType.SALE,
        store_code="ES-MAD-001",
        sku="111111-800-M",
        quantity=1,
        net_amount_local=Decimal("10.00"),
        currency="EUR",
        channel=Channel.STORE,
        event_ts=datetime(2026, 10, 1, 12, 0, tzinfo=UTC),
        version=1,
        exported_at=datetime(2026, 10, 2, 2, 0, tzinfo=UTC),
    )
    return replace(base, **overrides)
