"""Equivalence proof of the incremental silver/gold models against a full build, on real Snowflake.

    uv run python scripts/incremental_proof.py [--prefix OPS_] [--source-schema BRONZE] [--keep]

Method (docs/incrementalidad.md). Nothing here touches the schemas of the source (read-only clone) or any
schema that does not start with the prefix. Not part of CI: it spends warehouse time.

1. CLONE `<source>` into `<prefix>BRONZE` and spread its `_LOADED_AT` over days, so the batches look like
   daily loads (the real ones are minutes apart because they were replayed in one sitting).
2. REPLAY. Remove the rows loaded after cut 0, build in full (state S0), put the rows back batch by batch in
   `_LOADED_AT` order and run the INCREMENTAL build after each one.
3. COMPARE every silver and gold table with a fresh FULL build of the complete clone (`<prefix>REF_`): row
   counts, EXCEPT in both directions and an order-independent hash, on the columns that are not bookkeeping.
4. SCENARIOS on top of that state, each followed by an incremental run, a fresh full build and the same
   comparison, plus a check that the scenario really changed something: a late version of a line (a
   correction, a quantity 0 and an older version arriving late), a late catalog row that changes older lines,
   a late FX rate, a store whose timezone changes, and a SKU that never gets a catalog row.
5. `dbt test` (data and unit tests) on the incremental result, and timings: median of the last three
   incremental runs against the median of three full refreshes.

Exit code 0 only when every comparison is empty, every scenario changed what it should and dbt test passes.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

REPLAYED = ("POS_A_MESSAGES", "CATALOG_MESSAGES", "POS_B_LINES", "STORE_SNAPSHOTS", "FX_RATES")
LAYERS = ("SILVER", "GOLD")
# Fractions of the load timeline where the replay cuts; the last cuts are added from the final loads.
CUT_FRACTIONS = (0.5, 0.7, 0.85, 0.93)
SPREAD_FACTOR = 1000  # seconds of timeline per second of real load: minutes apart become ~days apart
_SUCCESS = re.compile(
    r"OK created sql (?:incremental|table|view) model (\S+) .*\[SUCCESS (\d+) in ([\d.]+)s\]"
)


# --- pure helpers (tested in tests/scripts/test_incremental_proof.py) ---------------------------------


def pick_cuts(timeline: Sequence[object], fractions: Sequence[float] = CUT_FRACTIONS, tail: int = 3) -> list:
    """Cut points over a sorted list of distinct load times: the given fractions of it, then the last
    `tail` loads before the final one. Strictly increasing, so no batch is empty by construction."""
    if len(timeline) < len(fractions) + tail + 2:
        raise ValueError(
            f"need at least {len(fractions) + tail + 2} distinct load times, got {len(timeline)}"
        )
    picked = [timeline[int(len(timeline) * f)] for f in fractions] + list(timeline[-tail - 1 : -1])
    cuts: list = []
    for cut in picked:
        if not cuts or cut > cuts[-1]:
            cuts.append(cut)
    return cuts


def batches(cuts: Sequence[object]) -> list[tuple[object, object | None]]:
    """(after, up to and including) for each batch to replay; None as upper bound means 'everything left'."""
    bounds = [*cuts, None]
    return [(bounds[i], bounds[i + 1]) for i in range(len(cuts))]


def comparison_sql(left: str, right: str, columns: Sequence[str]) -> dict[str, str]:
    """The four statements that must agree between two relations on `columns`."""
    cols = ", ".join(columns)
    return {
        "rows_left": f"select count(*) from {left}",
        "rows_right": f"select count(*) from {right}",
        "left_minus_right": f"select count(*) from (select {cols} from {left} except select {cols} from {right})",
        "right_minus_left": f"select count(*) from (select {cols} from {right} except select {cols} from {left})",
        "hash_left": f"select hash_agg({cols}) from {left}",
        "hash_right": f"select hash_agg({cols}) from {right}",
    }


def is_bookkeeping(column: str) -> bool:
    return column.startswith("_")


def median_seconds(values: Sequence[float]) -> float:
    return statistics.median(values)


# --- warehouse and dbt -----------------------------------------------------------------------------


class Warehouse:
    def __init__(self) -> None:
        from retail.config import SnowflakeSettings
        from retail.infrastructure.snowflake.connection import connect

        # No prefix and PUBLIC: this tool names the schemas it uses, in full.
        settings = dataclasses.replace(SnowflakeSettings.from_env(), schema_prefix="")
        self._connection = connect(settings, schema="PUBLIC", query_tag="ops-incremental-proof")

    def run(self, sql: str, params: Sequence[object] | None = None) -> list[tuple]:
        with self._connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall() if cursor.description else []

    def scalar(self, sql: str, params: Sequence[object] | None = None):
        return self.run(sql, params)[0][0]

    def close(self) -> None:
        self._connection.close()


@dataclass
class DbtRun:
    seconds: float
    models: dict[str, tuple[int, float]] = field(default_factory=dict)  # name -> (rows, seconds)
    summary: str = ""  # dbt's final 'Done. PASS=... TOTAL=...' line


class Dbt:
    def __init__(self, workdir: Path) -> None:
        self._workdir = workdir
        self.runs = 0

    def __call__(self, prefix: str, *args: str, lookback_hours: int | None = None) -> DbtRun:
        self.runs += 1
        argv = [
            str(Path(sys.executable).parent / "dbt"),
            *args,
            "--project-dir", str(ROOT / "dbt"),
            "--profiles-dir", str(ROOT / "dbt"),
            "--target-path", str(self._workdir / "target"),
            "--log-path", str(self._workdir / "logs"),
        ]  # fmt: skip
        if lookback_hours is not None:
            argv += ["--vars", json.dumps({"incremental_lookback_hours": lookback_hours})]
        env = {**os.environ, "SNOWFLAKE_SCHEMA_PREFIX": prefix}
        started = time.monotonic()
        done = subprocess.run(argv, capture_output=True, text=True, env=env, check=False)
        seconds = time.monotonic() - started
        out = re.sub(r"\x1b\[[0-9;]*m", "", done.stdout)
        if done.returncode != 0:
            bad = [line for line in out.splitlines() if re.search(r"\b(FAIL|ERROR)\b", line)]
            raise RuntimeError(
                f"dbt {' '.join(args)} failed ({prefix}):\n" + "\n".join(bad[:30]) + f"\n{out[-1500:]}"
            )
        models = {
            m.group(1).split(".")[-1]: (int(m.group(2)), float(m.group(3))) for m in _SUCCESS.finditer(out)
        }
        done_line = re.search(r"Done\. PASS=.*TOTAL=\d+", out)
        return DbtRun(seconds, models, done_line.group(0) if done_line else "")


# --- the proof ---------------------------------------------------------------------------------------


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def say(self, text: str = "") -> None:
        print(text, flush=True)
        self.lines.append(text)

    def fail(self, text: str) -> None:
        self.failures.append(text)
        self.say(f"FAIL {text}")


class Proof:
    def __init__(self, wh: Warehouse, dbt: Dbt, prefix: str, source: str, report: Report) -> None:
        self.wh, self.dbt, self.report = wh, dbt, report
        self.inc, self.ref, self.source = prefix, f"{prefix}REF_", source
        self.bronze = f"{self.inc}BRONZE"

    # -- setup / teardown
    def drop_all(self) -> None:
        for prefix in (self.inc, self.ref):
            for layer in ("BRONZE", *LAYERS):
                self.wh.run(f"drop schema if exists {prefix}{layer} cascade")

    def clone_and_spread(self) -> None:
        self.wh.run(f"create schema {self.bronze} clone {self.source}")
        union = " union all ".join(f"select min(_loaded_at) m from {self.bronze}.{t}" for t in REPLAYED)
        origin = self.wh.scalar(f"select min(m) from ({union})")
        for table in REPLAYED:
            self.wh.run(
                f"update {self.bronze}.{table} set _loaded_at = "
                f"dateadd(second, datediff(second, ?::timestamp_ntz, _loaded_at) * {SPREAD_FACTOR}, ?::timestamp_ntz)",
                (origin, origin),
            )

    def timeline(self) -> list:
        union = " union ".join(f"select _loaded_at t from {self.bronze}.{t}" for t in REPLAYED)
        return [r[0] for r in self.wh.run(f"select t from ({union}) order by t")]

    # -- replay
    def hold_back(self, cut0) -> None:
        for table in REPLAYED:
            self.wh.run(
                f"create or replace table {self.bronze}._REPLAY_{table} as "
                f"select * from {self.bronze}.{table} where _loaded_at > ?",
                (cut0,),
            )
            self.wh.run(f"delete from {self.bronze}.{table} where _loaded_at > ?", (cut0,))

    def put_back(self, after, upto) -> int:
        total = 0
        for table in REPLAYED:
            where = "_loaded_at > ?" + (" and _loaded_at <= ?" if upto is not None else "")
            params = (after, upto) if upto is not None else (after,)
            total += self.wh.run(
                f"insert into {self.bronze}.{table} select * from {self.bronze}._REPLAY_{table} where {where}",
                params,
            )[0][0]
        return total

    def drop_replay_tables(self) -> None:
        for table in REPLAYED:
            self.wh.run(f"drop table if exists {self.bronze}._REPLAY_{table}")

    # -- comparison
    def reference_build(self) -> float:
        self.wh.run(f"create or replace schema {self.ref}BRONZE clone {self.bronze}")
        return self.dbt(self.ref, "run", "--full-refresh").seconds

    def compare(self, title: str) -> bool:
        ok = True
        rows = []
        for layer in LAYERS:
            query = "select table_name from information_schema.tables where table_schema = ?"
            tables = sorted(
                {r[0] for r in self.wh.run(query, (f"{self.inc}{layer}",))}
                & {r[0] for r in self.wh.run(query, (f"{self.ref}{layer}",))}
            )
            for table in tables:
                left, right = f"{self.inc}{layer}.{table}", f"{self.ref}{layer}.{table}"
                columns = self._common_columns(f"{self.inc}{layer}", f"{self.ref}{layer}", table)
                got = {k: self.wh.scalar(sql) for k, sql in comparison_sql(left, right, columns).items()}
                same = (
                    got["rows_left"] == got["rows_right"]
                    and got["left_minus_right"] == 0
                    and got["right_minus_left"] == 0
                    and got["hash_left"] == got["hash_right"]
                )
                ok &= same
                rows.append((layer, table, got, same))
        self.report.say(f"-- {title}")
        for layer, table, got, same in rows:
            self.report.say(
                f"   {'ok  ' if same else 'DIFF'} {layer}.{table:<26} rows inc={got['rows_left']:>7} full={got['rows_right']:>7}"
                f"  inc-full={got['left_minus_right']}  full-inc={got['right_minus_left']}"
            )
        if not ok:
            self.report.fail(f"{title}: incremental and full builds differ")
        return ok

    def _common_columns(self, left: str, right: str, table: str) -> list[str]:
        query = "select column_name from information_schema.columns where table_schema = ? and table_name = ?"
        a = {r[0] for r in self.wh.run(query, (left, table))}
        b = {r[0] for r in self.wh.run(query, (right, table))}
        return sorted(c for c in a & b if not is_bookkeeping(c))

    # -- scenarios helpers
    def end_of_timeline(self) -> str:
        union = " union all ".join(f"select max(_loaded_at) m from {self.bronze}.{t}" for t in REPLAYED)
        return str(self.wh.scalar(f"select dateadd(day, 1, max(m)) from ({union})"))

    def next_offset(self, table: str = "POS_A_MESSAGES") -> int:
        return int(self.wh.scalar(f"select max(kafka_offset) from {self.bronze}.{table}")) + 1

    def insert_message(
        self, table: str, source_row: tuple, raw_value: str, offset: int, loaded_at: str
    ) -> None:
        topic, partition, _, key, ts, schema_version = source_row
        self.wh.run(
            f"insert into {self.bronze}.{table} (kafka_topic, kafka_partition, kafka_offset, kafka_key, "
            "kafka_timestamp_ms, schema_version, raw_value, _loaded_at) select ?, ?, ?, ?, ?, ?, ?, ?::timestamp_ntz",
            (topic, partition, offset, key, ts, schema_version, raw_value, loaded_at),
        )


def run_scenarios(proof: Proof, lookback: int) -> None:
    report = proof.report
    gold = f"{proof.inc}GOLD"
    silver = f"{proof.inc}SILVER"
    scenarios: list[tuple[str, callable, callable]] = [
        (
            "late versions of a line (correction, quantity 0, older version arriving late)",
            s_line_versions,
            c_line_versions,
        ),
        ("late catalog row that changes older lines", s_late_catalog, c_late_catalog),
        ("late FX rate for a day without one", s_late_fx, c_late_fx),
        ("store whose timezone changes", s_timezone, c_timezone),
        ("SKU that never gets a catalog row", s_never_sku, c_never_sku),
    ]
    for title, apply, check in scenarios:
        ctx: dict = {"gold": gold, "silver": silver, "loaded_at": proof.end_of_timeline()}
        apply(proof, ctx)
        run = proof.dbt(proof.inc, "run", lookback_hours=lookback)
        report.say(f"== scenario: {title}")
        report.say(
            "   incremental rewrote: "
            + ", ".join(f"{m}={r}" for m, (r, _) in run.models.items() if m in INCREMENTAL)
        )
        proof.reference_build()
        proof.compare(f"scenario: {title}")
        for problem in check(proof, ctx):
            report.fail(f"scenario '{title}': {problem}")


INCREMENTAL = {"stg_pos_a_lines", "stg_pos_b_lines", "fct_sales_line"}
ISO = 'YYYY-MM-DD"T"HH24:MI:SS"Z"'


def _pos_a_ticket(proof: Proof, where: str = "") -> tuple[tuple, dict]:
    """A valid, single-version sale of a known store with at least one line, as (message columns, JSON)."""
    rows = proof.wh.run(
        "select kafka_topic, kafka_partition, kafka_offset, kafka_key, kafka_timestamp_ms, schema_version, raw_value "
        f"from {proof.bronze}.POS_A_MESSAGES where try_parse_json(raw_value):ticket_id is not null "
        "and try_parse_json(raw_value):ticket_type::string = 'SALE' and array_size(try_parse_json(raw_value):lines) >= 2 "
        f"and try_parse_json(raw_value):version::number = 1 {where} order by kafka_offset limit 1 offset 500"
    )
    row = rows[0]
    return row[:6], json.loads(row[6])


def s_line_versions(proof: Proof, ctx: dict) -> None:
    at = ctx["loaded_at"]
    offset = proof.next_offset()
    # a) a correction: version 2, first line's amount doubled
    meta, ticket = _pos_a_ticket(proof)
    ctx["a"] = (ticket["ticket_id"], ticket["lines"][0]["line_no"])
    ctx["a_before"] = proof.wh.run(
        f"select net_amount_local from {ctx['gold']}.fct_sales_line where ticket_id = ? and line_no = ?",
        ctx["a"],
    )
    new_amount = round(float(ticket["lines"][0]["net_amount"]) * 2 + 1, 2)
    ticket["version"], ticket["exported_at"] = 2, "2031-01-01T00:00:00Z"
    ticket["lines"][0]["net_amount"] = new_amount
    ctx["a_new"] = new_amount
    proof.insert_message("POS_A_MESSAGES", meta, json.dumps(ticket), offset, at)
    # b) the latest version has quantity 0: the line must disappear
    meta, ticket = _pos_a_ticket(proof, f"and kafka_offset > {meta[2]}")
    ctx["b"] = (ticket["ticket_id"], ticket["lines"][0]["line_no"])
    ctx["b_before"] = proof.wh.scalar(
        f"select count(*) from {ctx['gold']}.fct_sales_line where ticket_id = '{ctx['b'][0]}' and line_no = {ctx['b'][1]}"
    )
    ticket["version"], ticket["exported_at"] = 2, "2031-01-01T00:00:00Z"
    ticket["lines"][0]["qty"] = 0
    proof.insert_message("POS_A_MESSAGES", meta, json.dumps(ticket), offset + 1, at)
    # c) an older version that arrives late with other numbers: it must be ignored
    rows = proof.wh.run(
        "select kafka_topic, kafka_partition, kafka_offset, kafka_key, kafka_timestamp_ms, schema_version, raw_value "
        f"from {proof.bronze}.POS_A_MESSAGES where try_parse_json(raw_value):version::number = 2 "
        "and try_parse_json(raw_value):ticket_id is not null and array_size(try_parse_json(raw_value):lines) >= 1 "
        "and try_parse_json(raw_value):ticket_id::string not in (?, ?) order by kafka_offset limit 1",
        (ctx["a"][0], ctx["b"][0]),
    )
    meta, ticket = rows[0][:6], json.loads(rows[0][6])
    ctx["c"] = (ticket["ticket_id"], ticket["lines"][0]["line_no"])
    ctx["c_before"] = proof.wh.run(
        f"select net_amount_local from {ctx['gold']}.fct_sales_line where ticket_id = ? and line_no = ?",
        ctx["c"],
    )
    ticket["version"] = 1
    ticket["exported_at"] = "2031-06-01T00:00:00Z"
    ticket["lines"][0]["net_amount"] = 987654.32
    proof.insert_message("POS_A_MESSAGES", meta, json.dumps(ticket), offset + 2, at)


def c_line_versions(proof: Proof, ctx: dict) -> list[str]:
    problems = []
    gold = ctx["gold"]
    now = proof.wh.run(
        f"select net_amount_local from {gold}.fct_sales_line where ticket_id = ? and line_no = ?", ctx["a"]
    )
    if not now or float(now[0][0]) != round(ctx["a_new"], 2):
        problems.append(f"the correction was not applied: {now} expected {round(ctx['a_new'], 2)}")
    if ctx["b_before"] != 1:
        problems.append("setup: the quantity-0 line was not in the fact before")
    gone = proof.wh.scalar(
        f"select count(*) from {gold}.fct_sales_line where ticket_id = '{ctx['b'][0]}' and line_no = {ctx['b'][1]}"
    )
    if gone != 0:
        problems.append("the line whose latest version has quantity 0 is still in the fact")
    same = proof.wh.run(
        f"select net_amount_local from {gold}.fct_sales_line where ticket_id = ? and line_no = ?", ctx["c"]
    )
    if same != ctx["c_before"]:
        problems.append(f"an older version that arrived late changed the line: {ctx['c_before']} -> {same}")
    return problems


def s_late_catalog(proof: Proof, ctx: dict) -> None:
    sku, mid = proof.wh.run(
        f"select sku, median(datediff('second', '2026-01-01'::timestamp_ntz, event_ts_utc)) m "
        f"from {ctx['silver']}.stg_pos_a_lines group by sku having count(*) >= 30 order by count(*) desc limit 1"
    )[0]
    changed_at = proof.wh.scalar(
        f"select to_char(dateadd(second, {int(mid)}, '2026-01-01'::timestamp_ntz), '{ISO}')"
    )
    rows = proof.wh.run(
        "select kafka_topic, kafka_partition, kafka_offset, kafka_key, kafka_timestamp_ms, schema_version, raw_value "
        f"from {proof.bronze}.CATALOG_MESSAGES where try_parse_json(raw_value):sku::string = ? "
        "and try_parse_json(raw_value):after is not null order by try_parse_json(raw_value):seq::number desc limit 1",
        (sku,),
    )
    meta, event = rows[0][:6], json.loads(rows[0][6])
    max_seq = proof.wh.scalar(
        f"select max(try_parse_json(raw_value):seq::number) from {proof.bronze}.CATALOG_MESSAGES"
    )
    event.update(seq=int(max_seq) + 1, op="U", changed_at=changed_at)
    event["after"].update(family="LATE-FAMILY", list_price_eur=99.99)
    ctx["sku"], ctx["changed_at"] = sku, changed_at
    ctx["before"] = proof.wh.run(
        f"select count_if(family = 'LATE-FAMILY'), count(*) from {ctx['gold']}.fct_sales_line where sku = ?",
        (sku,),
    )[0]
    proof.insert_message(
        "CATALOG_MESSAGES", meta, json.dumps(event), proof.next_offset("CATALOG_MESSAGES"), ctx["loaded_at"]
    )


def c_late_catalog(proof: Proof, ctx: dict) -> list[str]:
    after, total = proof.wh.run(
        f"select count_if(family = 'LATE-FAMILY'), count(*) from {ctx['gold']}.fct_sales_line where sku = ?",
        (ctx["sku"],),
    )[0]
    older = proof.wh.run(
        f"select count(*) from {ctx['gold']}.fct_sales_line where sku = ? and family = 'LATE-FAMILY' "
        f"and event_ts_utc < to_timestamp_ntz(?, '{ISO}')",
        (ctx["sku"], ctx["changed_at"]),
    )[0][0]
    problems = []
    if not 0 < after < total:
        problems.append(f"the late row should re-enrich only the lines after it: {after} of {total} lines")
    if older:
        problems.append(f"{older} lines before the late row's instant got its family")
    return problems


def s_late_fx(proof: Proof, ctx: dict) -> None:
    currency, day = proof.wh.run(
        f"select f.currency, f.business_date from {ctx['gold']}.fct_sales_line f "
        f"left join {proof.bronze}.FX_RATES r on r.currency = f.currency and r.rate_date = f.business_date "
        "where f.currency <> 'EUR' and r.rate_date is null group by 1, 2 order by count(*) desc limit 1"
    )[0]
    previous = proof.wh.scalar(
        f"select units_per_eur from {ctx['gold']}.fct_fx_rate where currency = ? and rate_date = ?",
        (currency, day),
    )
    ctx["fx"] = (currency, day, previous)
    ctx["lines_before"] = proof.wh.run(
        f"select sum(net_amount_eur), count(*) from {ctx['gold']}.fct_sales_line where currency = ? and business_date = ?",
        (currency, day),
    )[0]
    proof.wh.run(
        f"insert into {proof.bronze}.FX_RATES (rate_date, currency, units_per_eur, _loaded_at) "
        "select ?, ?, ? * 1.25, ?::timestamp_ntz",
        (day, currency, previous, ctx["loaded_at"]),
    )


def c_late_fx(proof: Proof, ctx: dict) -> list[str]:
    currency, day, _ = ctx["fx"]
    now = proof.wh.run(
        f"select sum(net_amount_eur), count(*) from {ctx['gold']}.fct_sales_line where currency = ? and business_date = ?",
        (currency, day),
    )[0]
    if now[1] != ctx["lines_before"][1] or now[0] == ctx["lines_before"][0]:
        return [
            f"the late rate did not change the EUR amounts of {currency} on {day}: {ctx['lines_before']} -> {now}"
        ]
    return []


def s_timezone(proof: Proof, ctx: dict) -> None:
    store = proof.wh.scalar(
        f"select store_code from {ctx['gold']}.fct_sales_line where source_system = 'pos-a' "
        "group by 1 order by count(*) desc limit 1"
    )
    ctx["store"] = store
    proof.wh.run(
        f"create or replace table {proof.bronze}._PRE_TZ as select ticket_id, line_no, business_date from "
        f"{ctx['gold']}.fct_sales_line where store_code = ?",
        (store,),
    )
    proof.wh.run(
        f"insert into {proof.bronze}.STORE_SNAPSHOTS (snapshot_date, store_code, name, country_code, city, currency, "
        "timezone, pos_system, region, format, opened_on, _loaded_at) "
        "select dateadd(day, 1, max(snapshot_date)), store_code, any_value(name), any_value(country_code), any_value(city), "
        "any_value(currency), 'Pacific/Auckland', any_value(pos_system), any_value(region), any_value(format), "
        f"any_value(opened_on), ?::timestamp_ntz from {proof.bronze}.STORE_SNAPSHOTS where store_code = ? group by store_code",
        (ctx["loaded_at"], store),
    )


def c_timezone(proof: Proof, ctx: dict) -> list[str]:
    moved = proof.wh.scalar(
        f"select count(*) from {ctx['gold']}.fct_sales_line f join {proof.bronze}._PRE_TZ p "
        "on p.ticket_id = f.ticket_id and p.line_no = f.line_no where f.business_date <> p.business_date"
    )
    proof.wh.run(f"drop table if exists {proof.bronze}._PRE_TZ")
    return [] if moved else [f"the timezone change did not move any business date of {ctx['store']}"]


def s_never_sku(proof: Proof, ctx: dict) -> None:
    meta, ticket = _pos_a_ticket(proof)
    ticket["ticket_id"] = "E2E-NEVER-SKU-1"
    ticket["version"] = 1
    for line in ticket["lines"]:
        line["sku"] = "NO-SUCH-SKU"
    ctx["ticket"] = ticket["ticket_id"]
    proof.insert_message("POS_A_MESSAGES", meta, json.dumps(ticket), proof.next_offset(), ctx["loaded_at"])


def c_never_sku(proof: Proof, ctx: dict) -> list[str]:
    problems = []
    in_silver = proof.wh.scalar(
        f"select count(*) from {ctx['silver']}.stg_pos_a_lines where ticket_id = '{ctx['ticket']}'"
    )
    in_fact = proof.wh.scalar(
        f"select count(*) from {ctx['gold']}.fct_sales_line where ticket_id = '{ctx['ticket']}'"
    )
    if not in_silver:
        problems.append("setup: the ticket did not reach silver")
    if in_fact:
        problems.append("a line whose SKU has no catalog history is in the fact")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--prefix", default="OPS_", help="schema prefix owned by this proof (default OPS_)")
    parser.add_argument("--source-schema", default="BRONZE", help="bronze schema to clone (read only)")
    parser.add_argument("--lookback-hours", type=int, default=6)
    parser.add_argument("--keep", action="store_true", help="do not drop the schemas at the end")
    args = parser.parse_args(argv)
    prefix = args.prefix.upper()
    if prefix in ("", "BRONZE", "SILVER", "GOLD") or not re.fullmatch(r"[A-Z][A-Z0-9]*_", prefix):
        print(f"refusing prefix {prefix!r}: it must look like OPS_ and never be empty", file=sys.stderr)
        return 2

    report, wh = Report(), Warehouse()
    with tempfile.TemporaryDirectory(prefix="dbt-proof-") as scratch:
        dbt = Dbt(Path(scratch))
        proof = Proof(wh, dbt, prefix, args.source_schema.upper(), report)
        try:
            proof.drop_all()
            proof.clone_and_spread()
            timeline = proof.timeline()
            cuts = pick_cuts(timeline)
            report.say(
                f"load timeline: {len(timeline)} distinct load times, cuts at {[str(c) for c in cuts]}"
            )
            proof.hold_back(cuts[0])
            full0 = dbt(prefix, "run", "--full-refresh", lookback_hours=args.lookback_hours)
            report.say(f"S0 full build: {full0.seconds:.1f}s")
            incremental_times = []
            for i, (after, upto) in enumerate(batches(cuts), start=1):
                put = proof.put_back(after, upto)
                run = dbt(prefix, "run", lookback_hours=args.lookback_hours)
                incremental_times.append(run.seconds)
                report.say(
                    f"batch {i}: +{put} bronze rows, incremental run {run.seconds:.1f}s, rewrote "
                    + ", ".join(f"{m}={r}" for m, (r, _) in run.models.items() if m in INCREMENTAL)
                )
            proof.drop_replay_tables()
            report.say(f"reference full build: {proof.reference_build():.1f}s")
            proof.compare("replay by batches vs full build of the complete clone")

            report.say(
                "== dbt test on the replayed incremental result (data and unit tests, before any scenario edits the data)"
            )
            tests = dbt(prefix, "test", lookback_hours=args.lookback_hours)
            report.say(f"   dbt test passed in {tests.seconds:.1f}s: {tests.summary}")

            run_scenarios(proof, args.lookback_hours)

            full_times = [
                dbt(prefix, "run", "--full-refresh", lookback_hours=args.lookback_hours).seconds
                for _ in range(3)
            ]
            last_three = incremental_times[-3:]
            inc_median, full_median = median_seconds(last_three), median_seconds(full_times)
            report.say("== timings (wall clock of `dbt run`, includes ~3 s of dbt start-up)")
            report.say(
                f"   incremental, last 3 daily batches: {[round(t, 1) for t in last_three]} median {inc_median:.1f}s"
            )
            report.say(
                f"   full refresh, 3 runs:              {[round(t, 1) for t in full_times]} median {full_median:.1f}s"
            )
            report.say(f"   incremental is {100 * (1 - inc_median / full_median):.0f}% less than full")
        except Exception as error:  # report and still clean up
            report.fail(f"{type(error).__name__}: {error}")
        finally:
            if not args.keep:
                proof.drop_all()
            wh.close()
            report.say(f"dbt invocations: {dbt.runs}")
    report.say(
        "RESULT: " + ("EQUIVALENT in every comparison and scenario" if not report.failures else "FAILED")
    )
    return 0 if not report.failures else 1


if __name__ == "__main__":
    sys.exit(main())
