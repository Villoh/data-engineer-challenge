"""SnowflakeWarehouse against a recording fake connection: the SQL it sends, not what Snowflake does."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from retail.adapters.snowflake.loader import DEFAULT_SQL_DIR, SnowflakeWarehouse

from retail.ports.warehouse import PipelineRun
from tests.adapters.snowflake_loader.fake_connection import FakeDatabase, normalized

KEY = ("KAFKA_TOPIC", "KAFKA_PARTITION", "KAFKA_OFFSET")


def message(offset: int) -> dict:
    return {
        "KAFKA_TOPIC": "pos-a.tickets",
        "KAFKA_PARTITION": 0,
        "KAFKA_OFFSET": offset,
        "RAW_VALUE": f'{{"n":{offset}}}',
    }


@pytest.fixture
def sql_dir(tmp_path: Path) -> Path:
    for layer, name, text in (
        ("bronze", "002_second.sql", "CREATE TABLE IF NOT EXISTS B2 (X NUMBER);"),
        ("bronze", "001_first.sql", "CREATE TABLE IF NOT EXISTS B1 (\n  X NUMBER\n);"),
        ("gold", "001_runs.sql", "CREATE TABLE IF NOT EXISTS G1 (X NUMBER);"),
    ):
        (tmp_path / layer).mkdir(exist_ok=True)
        (tmp_path / layer / name).write_text(text)
    return tmp_path


def warehouse_on(db: FakeDatabase, sql_dir: Path = DEFAULT_SQL_DIR) -> SnowflakeWarehouse:
    return SnowflakeWarehouse(db.connect, schema_prefix="DEV_", sql_dir=sql_dir)


# --- ensure_objects ------------------------------------------------------------------------------


def test_ensure_objects_creates_the_schemas_then_runs_each_layer_in_filename_order(sql_dir):
    db = FakeDatabase()

    warehouse_on(db, sql_dir).ensure_objects()

    assert db.sql() == [
        "CREATE SCHEMA IF NOT EXISTS DEV_BRONZE",
        "CREATE SCHEMA IF NOT EXISTS DEV_SILVER",
        "CREATE SCHEMA IF NOT EXISTS DEV_GOLD",
        "USE SCHEMA DEV_BRONZE",
        "CREATE TABLE IF NOT EXISTS B1 ( X NUMBER );",
        "CREATE TABLE IF NOT EXISTS B2 (X NUMBER);",
        "USE SCHEMA DEV_GOLD",
        "CREATE TABLE IF NOT EXISTS G1 (X NUMBER);",
    ]
    assert (db.opened, db.closed) == (1, 1)


def test_comment_lines_are_stripped_before_a_file_is_split_into_statements(tmp_path):
    (tmp_path / "bronze").mkdir()
    (tmp_path / "gold").mkdir()
    (tmp_path / "gold" / "001_y.sql").write_text(
        "-- only a comment\nCREATE TABLE IF NOT EXISTS C (X NUMBER);"
    )
    (tmp_path / "bronze" / "001_x.sql").write_text(
        "-- Written by the runner; a comment before the first statement.\n"
        "-- A second comment line.\n"
        "CREATE TABLE IF NOT EXISTS A (X NUMBER); -- trailing comment; with a semicolon\n"
        "-- between statements\n"
        "CREATE TABLE IF NOT EXISTS B (X NUMBER);\n"
    )
    db = FakeDatabase()

    warehouse_on(db, tmp_path).ensure_objects()

    assert db.sql()[3:] == [
        "USE SCHEMA DEV_BRONZE",
        "CREATE TABLE IF NOT EXISTS A (X NUMBER);",
        "CREATE TABLE IF NOT EXISTS B (X NUMBER);",
        "USE SCHEMA DEV_GOLD",
        "CREATE TABLE IF NOT EXISTS C (X NUMBER);",
    ]


def test_every_real_sql_file_yields_at_least_one_statement():
    db = FakeDatabase()

    warehouse_on(db).ensure_objects()

    created = [s for s in db.sql() if s.startswith("CREATE TABLE")]
    files = list(DEFAULT_SQL_DIR.glob("bronze/*.sql")) + list(DEFAULT_SQL_DIR.glob("gold/*.sql"))
    assert len(created) >= len(files)
    assert any("PIPELINE_RUNS" in s for s in created)


def test_the_default_sql_directory_is_the_one_of_the_project():
    assert sorted(p.name for p in (DEFAULT_SQL_DIR / "bronze").glob("*.sql"))
    assert (DEFAULT_SQL_DIR / "gold" / "001_pipeline_runs.sql").exists()


# --- insert_new ----------------------------------------------------------------------------------


def final_insert(db: FakeDatabase, table: str) -> str:
    (statement,) = [s for s in db.sql() if s.startswith(f"INSERT INTO {table} ")]
    return statement


def test_rows_are_staged_in_bulk_and_inserted_by_one_statement_that_skips_existing_keys():
    db = FakeDatabase(rowcount=2)
    rows = [message(0), message(1), message(2)]

    inserted = warehouse_on(db).insert_new("POS_A_MESSAGES", rows, KEY)

    assert inserted == 2  # what the final statement reports, not len(rows)
    assert db.layers == ["BRONZE"]
    (create,) = [s for s in db.sql() if s.startswith("CREATE TEMPORARY TABLE")]
    staging = re.fullmatch(r"CREATE TEMPORARY TABLE (\w+) LIKE POS_A_MESSAGES", create).group(1)
    assert staging != "POS_A_MESSAGES"
    (bulk,) = [s for s in db.statements if s.kind == "executemany"]
    assert bulk.sql == (
        f"INSERT INTO {staging} (KAFKA_TOPIC, KAFKA_PARTITION, KAFKA_OFFSET, RAW_VALUE) "
        "VALUES (%s, %s, %s, %s)"
    )
    assert bulk.params == [tuple(row.values()) for row in rows]

    insert = final_insert(db, "POS_A_MESSAGES")
    assert staging in insert
    assert "NOT EXISTS" in insert
    for column in KEY:
        assert re.search(rf"\w+\.{column} = \w+\.{column}\b", insert), column
    assert db.sql()[-1] == insert  # nothing after it that could fail the call halfway


def test_duplicate_keys_inside_one_call_are_inserted_once():
    db = FakeDatabase()

    warehouse_on(db).insert_new("POS_A_MESSAGES", [message(0), message(0)], KEY)

    assert "ROW_NUMBER() OVER (PARTITION BY KAFKA_TOPIC, KAFKA_PARTITION, KAFKA_OFFSET" in final_insert(
        db, "POS_A_MESSAGES"
    )


def test_a_large_load_is_sent_in_a_few_bulk_batches_not_row_by_row():
    db = FakeDatabase()
    rows = [message(i) for i in range(25_000)]

    warehouse_on(db).insert_new("POS_A_MESSAGES", rows, KEY)

    batches = [s for s in db.statements if s.kind == "executemany"]
    assert 1 <= len(batches) <= 5
    assert sum(len(b.params) for b in batches) == 25_000
    assert len([s for s in db.statements if s.kind == "execute"]) <= 3


def test_nothing_to_insert_does_not_even_connect():
    db = FakeDatabase()

    assert warehouse_on(db).insert_new("POS_A_MESSAGES", [], KEY) == 0
    assert db.opened == 0


@pytest.mark.parametrize(
    ("table", "rows"),
    [
        ("POS_A_MESSAGES; DROP TABLE X", [message(0)]),
        ("POS_A_MESSAGES", [{"KAFKA_TOPIC": "t", "RAW_VALUE) --": "x"}]),
    ],
)
def test_names_that_are_not_plain_identifiers_are_refused(table, rows):
    db = FakeDatabase()

    with pytest.raises(ValueError, match="identifier"):
        warehouse_on(db).insert_new(table, rows, ("KAFKA_TOPIC",))
    assert db.opened == 0


def test_the_connection_is_closed_even_when_a_statement_fails():
    db = FakeDatabase()
    db.fail_on = "INSERT INTO POS_A_MESSAGES "

    with pytest.raises(RuntimeError, match="driver error"):
        warehouse_on(db).insert_new("POS_A_MESSAGES", [message(0)], KEY)

    assert (db.opened, db.closed) == (1, 1)


# --- audit table and loaded files ----------------------------------------------------------------

RUN = PipelineRun(
    run_id="abc123",
    kind="run-day",
    from_date=date(2026, 10, 1),
    to_date=date(2026, 10, 6),
    last_business_date=date(2026, 10, 6),
    started_at=datetime(2026, 10, 7, 12, 0, tzinfo=UTC),
    finished_at=datetime(2026, 10, 7, 12, 5, tzinfo=UTC),
    status="SUCCESS",
)


def test_record_run_writes_one_row_to_the_gold_audit_table():
    db = FakeDatabase()

    warehouse_on(db).record_run(RUN)

    assert db.layers == ["GOLD"]
    (statement,) = db.statements
    assert statement.sql == (
        "INSERT INTO PIPELINE_RUNS (RUN_ID, KIND, FROM_DATE, TO_DATE, LAST_BUSINESS_DATE, STARTED_AT, "
        "FINISHED_AT, STATUS) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
    )
    assert statement.params == (
        "abc123",
        "run-day",
        date(2026, 10, 1),
        date(2026, 10, 6),
        date(2026, 10, 6),
        RUN.started_at,
        RUN.finished_at,
        "SUCCESS",
    )
    assert (db.opened, db.closed) == (1, 1)


def test_the_last_successful_run_is_the_newest_success():
    db = FakeDatabase(
        answers=[
            [
                (
                    "abc123",
                    "run-day",
                    date(2026, 10, 1),
                    date(2026, 10, 6),
                    date(2026, 10, 6),
                    RUN.started_at,
                    RUN.finished_at,
                    "SUCCESS",
                )
            ]
        ]
    )

    assert warehouse_on(db).last_successful_run() == RUN

    assert db.layers == ["GOLD"]
    query = db.sql()[0]
    assert "FROM PIPELINE_RUNS" in query
    assert "STATUS = 'SUCCESS'" in query
    assert query.endswith("ORDER BY FINISHED_AT DESC LIMIT 1")


def test_timestamps_without_a_zone_are_read_as_utc():
    naive = (RUN.started_at.replace(tzinfo=None), RUN.finished_at.replace(tzinfo=None))
    db = FakeDatabase(
        answers=[[("abc123", "run-day", date(2026, 10, 1), date(2026, 10, 6), None, *naive, "SUCCESS")]]
    )

    run = warehouse_on(db).last_successful_run()

    assert (run.started_at, run.finished_at) == (RUN.started_at, RUN.finished_at)
    assert run.last_business_date is None


def test_no_successful_run_yet():
    assert warehouse_on(FakeDatabase(answers=[[]])).last_successful_run() is None


def test_loaded_exports_are_the_file_and_sha_pairs_in_pos_b_lines():
    db = FakeDatabase(answers=[[("2026-10-06.csv.gz", "aa" * 32), ("2026-10-07.csv.gz", "bb" * 32)]])

    assert warehouse_on(db).loaded_exports() == frozenset(
        {("2026-10-06.csv.gz", "aa" * 32), ("2026-10-07.csv.gz", "bb" * 32)}
    )

    assert db.layers == ["BRONZE"]
    assert normalized(db.sql()[0]) == "SELECT DISTINCT SOURCE_FILE, SOURCE_SHA256 FROM POS_B_LINES"
