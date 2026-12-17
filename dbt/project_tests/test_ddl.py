"""Static checks of the idempotent DDL against the bronze contract (docs/referencia/bronze.md).

No Snowflake needed: the statements are parsed as text. Run with `uv run pytest dbt/project_tests`.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CREATE = re.compile(r"CREATE TABLE IF NOT EXISTS (\w+)\s*\((.*?)\n\)\s*;", re.DOTALL | re.IGNORECASE)

_KAFKA = {
    "KAFKA_TOPIC": "STRING",
    "KAFKA_PARTITION": "NUMBER",
    "KAFKA_OFFSET": "NUMBER",
    "KAFKA_KEY": "STRING",
    "KAFKA_TIMESTAMP_MS": "NUMBER",
    "SCHEMA_VERSION": "STRING",
    "RAW_VALUE": "STRING",
}
BRONZE = {
    "POS_A_MESSAGES": _KAFKA,
    "CATALOG_MESSAGES": _KAFKA,
    "POS_B_LINES": {
        "SOURCE_FILE": "STRING",
        "SOURCE_SHA256": "STRING",
        "EXPORT_DATE": "DATE",
        "ROW_NO": "NUMBER",
        **dict.fromkeys(
            [
                "TICKET_ID",
                "LINE_NO",
                "STORE_CODE",
                "LOCAL_DATETIME",
                "SKU",
                "QTY",
                "UNIT_PRICE",
                "DISCOUNT",
                "GROSS_AMOUNT",
                "NET_AMOUNT",
                "TAX_AMOUNT",
                "CURRENCY",
            ],
            "STRING",
        ),
    },
    "STORE_SNAPSHOTS": {
        "SNAPSHOT_DATE": "DATE",
        **dict.fromkeys(
            ["STORE_CODE", "NAME", "COUNTRY_CODE", "CITY", "CURRENCY", "TIMEZONE", "POS_SYSTEM"], "STRING"
        ),
        "REGION": "STRING",
        "FORMAT": "STRING",
        "OPENED_ON": "DATE",
    },
    "FX_RATES": {"RATE_DATE": "DATE", "CURRENCY": "STRING", "UNITS_PER_EUR": "NUMBER(18,8)"},
    "CONTROL_TOTALS": {
        "BUSINESS_DATE": "DATE",
        "STORE_CODE": "STRING",
        "CURRENCY": "STRING",
        "TICKETS": "NUMBER",
        "SALES_UNITS": "NUMBER",
        "SALES_NET": "NUMBER(18,2)",
        "RETURNS_UNITS": "NUMBER",
        "RETURNS_NET": "NUMBER(18,2)",
    },
    "REJECTS": {
        "SOURCE": "STRING",
        "REF": "STRING",
        "REASON": "STRING",
        "DETAIL": "STRING",
        "REJECTED_AT": "TIMESTAMP_NTZ",
    },
}
PIPELINE_RUNS = {
    "RUN_ID": "STRING",
    "KIND": "STRING",
    "FROM_DATE": "DATE",
    "TO_DATE": "DATE",
    "LAST_BUSINESS_DATE": "DATE",
    "STARTED_AT": "TIMESTAMP_NTZ",
    "FINISHED_AT": "TIMESTAMP_NTZ",
    "STATUS": "STRING",
}


def _tables(folder: str) -> dict[str, dict[str, str]]:
    """Table name -> column name -> normalized type, over every file of sql/<folder>, in filename order."""
    files = sorted((ROOT / "sql" / folder).glob("*.sql"))
    assert files, f"no DDL files in sql/{folder}"
    for f in files:
        assert re.match(r"\d{3}_", f.name), f"{f.name}: filenames must start with an order prefix"
    tables: dict[str, dict[str, str]] = {}
    for f in files:
        text = f.read_text()
        destructive = re.search(r"\b(DROP|CREATE\s+OR\s+REPLACE)\b", text, re.IGNORECASE)
        assert not destructive, f"{f.name}: not idempotent"
        for name, body in CREATE.findall(text):
            columns = {}
            for line in body.splitlines():
                line = line.strip().rstrip(",")
                if line:
                    column, ctype = line.split(None, 1)
                    columns[column.upper()] = re.sub(r"\s+", "", ctype.split(" DEFAULT")[0]).upper()
            tables[name.upper()] = columns
    return tables


def test_bronze_tables_match_the_contract() -> None:
    expected = {table: {**columns, "_LOADED_AT": "TIMESTAMP_NTZ"} for table, columns in BRONZE.items()}
    assert _tables("bronze") == expected


def test_bronze_load_timestamp_defaults_to_now() -> None:
    for f in (ROOT / "sql" / "bronze").glob("*.sql"):
        text = f.read_text().upper()
        default = "_LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()"
        assert text.count(default) == text.count("CREATE TABLE")


def test_gold_pipeline_runs_matches_the_contract() -> None:
    assert _tables("gold")["PIPELINE_RUNS"] == PIPELINE_RUNS
