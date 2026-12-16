"""In-memory WarehouseWriter with the insert_new semantics of the port: rows whose key exists are skipped."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from retail.ports.warehouse import PipelineRun, WarehouseWriter


class InMemoryWarehouse(WarehouseWriter):
    def __init__(self) -> None:
        self.tables: dict[str, dict[tuple, dict[str, Any]]] = {}
        self.keys: dict[str, tuple[str, ...]] = {}  # key columns each table was loaded with
        self.runs: list[PipelineRun] = []

    def ensure_objects(self) -> None:
        pass

    def insert_new(self, table: str, rows: Sequence[Mapping[str, Any]], key: Sequence[str]) -> int:
        self.keys[table] = tuple(key)
        stored = self.tables.setdefault(table, {})
        inserted = 0
        for row in rows:
            row_key = tuple(row[column] for column in key)
            if row_key not in stored:
                stored[row_key] = dict(row)
                inserted += 1
        return inserted

    def close(self) -> None:
        pass

    def record_run(self, run: PipelineRun) -> None:
        self.runs.append(run)

    def last_successful_run(self) -> PipelineRun | None:
        successes = [run for run in self.runs if run.status == "SUCCESS"]
        return max(successes, key=lambda run: run.finished_at, default=None)

    def loaded_exports(self) -> frozenset[tuple[str, str]]:
        return frozenset((row["SOURCE_FILE"], row["SOURCE_SHA256"]) for row in self.rows("POS_B_LINES"))

    def rows(self, table: str) -> list[dict[str, Any]]:
        return list(self.tables.get(table, {}).values())
