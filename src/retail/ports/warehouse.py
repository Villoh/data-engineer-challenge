"""Ports: Snowflake write side (ingestion, audit, transformations). Read side is ports.kpis."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class PipelineRun:
    run_id: str
    kind: str  # backfill | run-day
    from_date: date
    to_date: date
    last_business_date: date | None  # newest business date with data after the run
    started_at: datetime
    finished_at: datetime
    status: str  # SUCCESS | FAILED


class WarehouseWriter(Protocol):
    def ensure_objects(self) -> None:
        """Idempotent: schemas and bronze/audit tables (see docs/BRONZE.md)."""
        ...

    def insert_new(self, table: str, rows: Sequence[Mapping[str, Any]], key: Sequence[str]) -> int:
        """Insert the rows whose key is not already in the bronze table. Returns rows inserted.

        Idempotent: calling it twice with the same rows inserts nothing the second time.
        """
        ...

    def record_run(self, run: PipelineRun) -> None: ...


class Transformer(Protocol):
    def build(self) -> None:
        """Rebuild silver and gold from bronze (dbt). Idempotent."""
        ...
