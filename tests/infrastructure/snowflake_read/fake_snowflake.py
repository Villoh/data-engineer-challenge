"""A DB-API stand-in: tables are canned rows, a query is matched by the table after FROM."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any


class ObjectDoesNotExist(Exception):
    """Stands for snowflake.connector.errors.ProgrammingError (object does not exist)."""


class FakeDatabase:
    def __init__(self, tables: Mapping[str, Sequence[tuple[Any, ...]]]) -> None:
        self.tables = dict(tables)
        self.executed: list[str] = []
        self.opened = 0
        self.closed = 0

    def connect(self) -> FakeConnection:
        self.opened += 1
        return FakeConnection(self)


class FakeConnection:
    def __init__(self, db: FakeDatabase) -> None:
        self._db = db

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._db)

    def close(self) -> None:
        self._db.closed += 1


class FakeCursor:
    def __init__(self, db: FakeDatabase) -> None:
        self._db = db
        self._rows: Sequence[tuple[Any, ...]] = ()

    def execute(self, sql: str) -> None:
        self._db.executed.append(" ".join(sql.split()))
        table = re.search(r"\bFROM\s+(\w+)", sql, re.IGNORECASE).group(1).upper()
        if table not in self._db.tables:
            raise ObjectDoesNotExist(f"Object '{table}' does not exist or not authorized.")
        self._rows = self._db.tables[table]

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def close(self) -> None:
        pass
