"""A DB-API stand-in that records what it was asked to run. It does not interpret SQL."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


def normalized(sql: str) -> str:
    return " ".join(sql.split())


@dataclass(frozen=True)
class Statement:
    kind: str  # execute | executemany | script
    sql: str
    params: Any = None


class FakeDatabase:
    def __init__(self, *, rowcount: int = 0, answers: Sequence[Sequence[tuple]] = ()) -> None:
        self.statements: list[Statement] = []
        self.layers: list[str] = []  # the layer asked for at each connect
        self.opened = 0
        self.closed = 0
        self.rowcount = rowcount
        self.answers = list(answers)  # what fetchall returns, one entry per query
        self.fail_on: str | None = None  # a statement containing this text raises ...
        self.error: Exception | None = None  # ... this error (default: a RuntimeError) ...
        self.failures: int | None = None  # ... this many times (None: every time)

    def connect(self, layer: str) -> FakeConnection:
        self.layers.append(layer)
        self.opened += 1
        return FakeConnection(self)

    def sql(self) -> list[str]:
        return [statement.sql for statement in self.statements]


class FakeConnection:
    def __init__(self, db: FakeDatabase) -> None:
        self._db = db

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._db)

    def execute_string(self, script: str) -> list:
        self._db.statements.append(Statement("script", normalized(script)))
        return []

    def close(self) -> None:
        self._db.closed += 1


class FakeCursor:
    def __init__(self, db: FakeDatabase) -> None:
        self._db = db
        self._rows: list[tuple] = []

    @property
    def rowcount(self) -> int:
        return self._db.rowcount

    def execute(self, sql: str, params: Any = None) -> FakeCursor:
        self._record(Statement("execute", normalized(sql), params))
        self._rows = list(self._db.answers.pop(0)) if self._db.answers else []
        return self

    def executemany(self, sql: str, seq_of_params: Sequence[Any]) -> FakeCursor:
        self._record(Statement("executemany", normalized(sql), [tuple(params) for params in seq_of_params]))
        return self

    def fetchall(self) -> list[tuple]:
        return self._rows

    def close(self) -> None:
        pass

    def _record(self, statement: Statement) -> None:
        self._db.statements.append(statement)
        db = self._db
        if db.fail_on and db.fail_on in statement.sql and db.failures != 0:
            if db.failures is not None:
                db.failures -= 1
            raise db.error or RuntimeError(f"driver error on: {statement.sql}")
