"""Fixture readers shared by the ingest use-case tests."""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from retail.domain.models import FxRate, StoreRecord
from retail.ports.source import ExportFile, StoreSnapshot
from tests.fakes.bus import InMemoryBus

FIXTURES = Path(__file__).parents[2] / "fixtures"


def fixture_snapshots() -> dict[date, StoreSnapshot]:
    snapshots = {}
    for path in sorted((FIXTURES / "stores").glob("*.json")):
        day = date.fromisoformat(path.stem)
        stores = tuple(
            StoreRecord(**{**raw, "opened_on": date.fromisoformat(raw["opened_on"])})
            for raw in json.loads(path.read_text())
        )
        snapshots[day] = StoreSnapshot(day, stores)
    return snapshots


def fixture_fx() -> list[FxRate]:
    return [
        FxRate(date.fromisoformat(day["date"]), currency, Decimal(rate))
        for day in json.loads((FIXTURES / "fx_rates.json").read_text())
        for currency, rate in day["rates"].items()
    ]


def csv_lines(name: str) -> list[str]:
    return (FIXTURES / "pos_b" / name).read_text().splitlines()


def export(name: str, fixture: str, day: date) -> tuple[ExportFile, bytes]:
    payload = gzip.compress((FIXTURES / "pos_b" / fixture).read_bytes())
    records = len(csv_lines(fixture)) - 1
    return ExportFile("pos-b", day, name, records, hashlib.sha256(payload).hexdigest()), payload


def envelopes(path: str) -> list[dict]:
    return [json.loads(line) for line in (FIXTURES / path).read_text().splitlines() if line.strip()]


def publish(bus: InMemoryBus, topic: str, envelope: dict) -> None:
    headers = {name: value.encode() for name, value in envelope["headers"].items()}
    bus.publish(topic, envelope["key"], envelope["value"].encode(), headers)
