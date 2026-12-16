"""Access to tests/fixtures and small builders shared by the domain unit tests."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from retail.domain.models import Channel, FxRate, LineType, TicketLine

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
