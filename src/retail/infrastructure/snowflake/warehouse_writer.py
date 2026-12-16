"""WarehouseWriter on Snowflake: bronze loads, the audit table and the DDL under sql/.

A session per layer is opened on first use and kept until close(): a batch takes seconds and a login
as long, so a session per call would dominate a big load. A session Snowflake has expired is replaced
once and the call is repeated, which is safe because every call is idempotent.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from snowflake.connector.errors import Error

from retail.config import SnowflakeSettings
from retail.ports.warehouse import PipelineRun, WarehouseWriter

log = logging.getLogger(__name__)

# <repo>/sql in a checkout and <image>/sql in the image: the package is installed editable.
DEFAULT_SQL_DIR = Path(__file__).resolve().parents[4] / "sql"

LAYERS = ("BRONZE", "SILVER", "GOLD")
DDL_LAYERS = ("BRONZE", "GOLD")  # the layers with files under sql/
# The connection binds server-side (qmark), so a batch travels as one staged file; the size bounds memory.
BATCH_ROWS = 50_000
# 390111 session gone, 390112 session expired, 390114 authentication token expired.
_SESSION_EXPIRED = {390111, 390112, 390114}
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_COMMENT = re.compile(r"--[^\n]*")


class Connection(Protocol):
    def cursor(self) -> Any: ...

    def close(self) -> None: ...


def _identifier(name: str) -> str:
    if not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"not a plain SQL identifier: {name!r}")
    return name


def _statements(script: str) -> list[str]:
    # Comments go first: a file starts with them, and one may hold a semicolon.
    without_comments = _COMMENT.sub("", script)
    return [statement.strip() + ";" for statement in without_comments.split(";") if statement.strip()]


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value  # naive TIMESTAMP_NTZ is UTC


class SnowflakeWarehouse(WarehouseWriter):
    def __init__(
        self,
        connect: Callable[[str], Connection],
        *,
        schema_prefix: str = "",
        sql_dir: Path = DEFAULT_SQL_DIR,
    ) -> None:
        """`connect(layer)` opens a session whose schema is the bare layer (BRONZE, SILVER, GOLD)."""
        self._connect, self._prefix, self._sql_dir = connect, schema_prefix, sql_dir
        self._sessions: dict[str, Connection] = {}

    def close(self) -> None:
        for layer in list(self._sessions):
            self._drop(layer)

    def ensure_objects(self) -> None:
        """Only CREATE ... IF NOT EXISTS, so it is safe next to a running dbt build."""
        # Its own session: the USE SCHEMA statements would leave a cached one in the wrong schema.
        with closing(self._connect("BRONZE")) as connection, closing(connection.cursor()) as cursor:
            for layer in LAYERS:
                cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {self._prefix}{layer}")
            for layer in DDL_LAYERS:
                cursor.execute(f"USE SCHEMA {self._prefix}{layer}")
                for path in sorted((self._sql_dir / layer.lower()).glob("*.sql")):
                    for statement in _statements(path.read_text()):
                        cursor.execute(statement)

    def insert_new(self, table: str, rows: Sequence[Mapping[str, Any]], key: Sequence[str]) -> int:
        if not rows:
            return 0
        table, key = _identifier(table), [_identifier(column) for column in key]
        columns = [_identifier(column) for column in rows[0]]
        staging = f"STG_{table}"  # one per table and session, replaced on each call
        names = ", ".join(columns)
        insert_staged = f"INSERT INTO {staging} ({names}) VALUES ({', '.join(['?'] * len(columns))})"
        partition = ", ".join(key)
        matches = " AND ".join(f"t.{column} = s.{column}" for column in key)
        # One statement, so a failure leaves nothing half loaded; the window drops repeats of a key inside
        # the call, and NOT EXISTS the keys already in the table.
        insert_missing = (
            f"INSERT INTO {table} ({names}) SELECT {names} FROM ("
            f"SELECT {names}, ROW_NUMBER() OVER (PARTITION BY {partition} ORDER BY {key[0]}) AS RN "
            f"FROM {staging}) s WHERE s.RN = 1 AND NOT EXISTS (SELECT 1 FROM {table} t WHERE {matches})"
        )

        def load(cursor: Any) -> int:
            cursor.execute(f"CREATE OR REPLACE TEMPORARY TABLE {staging} LIKE {table}")
            for start in range(0, len(rows), BATCH_ROWS):
                batch = [tuple(row[column] for column in columns) for row in rows[start : start + BATCH_ROWS]]
                cursor.executemany(insert_staged, batch)
            cursor.execute(insert_missing)
            return cursor.rowcount

        return self._run("BRONZE", load)

    def record_run(self, run: PipelineRun) -> None:
        values = (
            run.run_id,
            run.kind,
            run.from_date,
            run.to_date,
            run.last_business_date,
            run.started_at,
            run.finished_at,
            run.status,
        )
        self._run(
            "GOLD",
            lambda cursor: cursor.execute(
                "INSERT INTO PIPELINE_RUNS (RUN_ID, KIND, FROM_DATE, TO_DATE, LAST_BUSINESS_DATE, "
                "STARTED_AT, FINISHED_AT, STATUS) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                values,
            ),
        )

    def last_successful_run(self) -> PipelineRun | None:
        rows = self._query(
            "GOLD",
            "SELECT RUN_ID, KIND, FROM_DATE, TO_DATE, LAST_BUSINESS_DATE, STARTED_AT, FINISHED_AT, STATUS "
            "FROM PIPELINE_RUNS WHERE STATUS = 'SUCCESS' ORDER BY FINISHED_AT DESC LIMIT 1",
        )
        if not rows:
            return None
        run_id, kind, from_date, to_date, last_business_date, started_at, finished_at, status = rows[0]
        return PipelineRun(
            run_id,
            kind,
            from_date,
            to_date,
            last_business_date,
            _as_utc(started_at),
            _as_utc(finished_at),
            status,
        )

    def loaded_exports(self) -> frozenset[tuple[str, str]]:
        rows = self._query("BRONZE", "SELECT DISTINCT SOURCE_FILE, SOURCE_SHA256 FROM POS_B_LINES")
        return frozenset((file, sha256) for file, sha256 in rows)

    def _query(self, layer: str, sql: str) -> list[tuple[Any, ...]]:
        def read(cursor: Any) -> list[tuple[Any, ...]]:
            cursor.execute(sql)
            return cursor.fetchall()

        return self._run(layer, read)

    def _run[T](self, layer: str, work: Callable[[Any], T]) -> T:
        for attempt in (1, 2):
            cursor = self._session(layer).cursor()
            try:
                return work(cursor)
            except Error as error:
                if attempt == 2 or error.errno not in _SESSION_EXPIRED:
                    raise
                log.warning("snowflake session expired, reconnecting layer=%s errno=%s", layer, error.errno)
                self._drop(layer)
            finally:
                with suppress(Error):  # closing a cursor of a dead session fails too
                    cursor.close()
        raise AssertionError("unreachable")

    def _session(self, layer: str) -> Connection:
        if layer not in self._sessions:
            self._sessions[layer] = self._connect(layer)
        return self._sessions[layer]

    def _drop(self, layer: str) -> None:
        session = self._sessions.pop(layer)
        try:
            session.close()
        except Error:
            log.debug("closing a snowflake session failed layer=%s", layer, exc_info=True)


def snowflake_warehouse(settings: SnowflakeSettings) -> SnowflakeWarehouse:
    # Imported here so that importing the package does not load the driver.
    from retail.infrastructure.snowflake.connection import connect

    return SnowflakeWarehouse(
        lambda layer: connect(settings, schema=layer, query_tag="retail-ingest"),
        schema_prefix=settings.schema_prefix,
    )
