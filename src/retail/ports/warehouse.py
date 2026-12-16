"""Ports: Snowflake write side (ingestion, audit, transformations). Read side is ports.kpis."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from retail.domain.models import EnrichedLine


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


class WarehouseWriter(ABC):
    @abstractmethod
    def ensure_objects(self) -> None:
        """Idempotent: schemas and bronze/audit tables (see docs/BRONZE.md)."""
        ...

    @abstractmethod
    def insert_new(self, table: str, rows: Sequence[Mapping[str, Any]], key: Sequence[str]) -> int:
        """Insert the rows whose key is not already in the bronze table. Returns rows inserted.

        Idempotent: calling it twice with the same rows inserts nothing the second time.
        """
        ...

    @abstractmethod
    def record_run(self, run: PipelineRun) -> None: ...

    @abstractmethod
    def last_successful_run(self) -> PipelineRun | None:
        """The newest run with status SUCCESS (by finished_at), or None. One cheap query."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Release the warehouse session(s). Idempotent; the writer reconnects lazily if used again."""
        ...

    @abstractmethod
    def loaded_exports(self) -> frozenset[tuple[str, str]]:
        """(SOURCE_FILE, SOURCE_SHA256) of every pos-b export already in bronze, one cheap query.

        A file is inserted in a single atomic statement, so presence means fully loaded.
        """
        ...


class Transformer(ABC):
    @abstractmethod
    def build(self) -> None:
        """Rebuild silver and gold from bronze (dbt). Idempotent."""
        ...


class SalesLineReader(ABC):
    """Read side used by the reconciliation tool: every row of GOLD.V_SALES_LINES.

    The view has no event_ts, so implementations fill the Unix epoch; reconciliation ignores it.
    """

    @abstractmethod
    def sales_lines(self) -> Iterable[EnrichedLine]: ...

    @abstractmethod
    def close(self) -> None: ...
