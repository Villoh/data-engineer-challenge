#!/usr/bin/env python3
"""Dev tool: derive small, real-shaped test fixtures from source-system/data into tests/fixtures/.

Runtime code never reads source-system/data; this script is the only reader and it only runs by hand:
    uv run python scripts/make_fixtures.py
Every case is found by a predicate (no hardcoded tickets), so the script fails loudly if a case disappears.
"""

from __future__ import annotations

import csv
import gzip
import json
import shutil
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "source-system" / "data"
OUT = ROOT / "tests" / "fixtures"


def jsonl_gz(name: str) -> list[dict]:
    with gzip.open(DATA / "events" / name, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def parse_value(env: dict) -> dict | None:
    try:
        return json.loads(env["value"])
    except json.JSONDecodeError:
        return None


def ts(v: dict) -> datetime:
    return datetime.fromisoformat(v["ts"].replace("Z", "+00:00"))


def num(x) -> Decimal:
    return Decimal(str(x).replace(",", "."))


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "pos_a").mkdir(parents=True)
    (OUT / "catalog").mkdir()
    (OUT / "stores").mkdir()
    (OUT / "pos_b").mkdir()

    tickets = jsonl_gz("pos-a.tickets.jsonl.gz")
    catalog = jsonl_gz("catalog.products.jsonl.gz")
    cat_vals = [parse_value(e) for e in catalog]
    first_change: dict[str, datetime] = {}
    for v in cat_vals:
        if v is not None:
            at = datetime.fromisoformat(v["changed_at"].replace("Z", "+00:00"))
            first_change[v["sku"]] = min(at, first_change.get(v["sku"], at))

    good = [(e, parse_value(e)) for e in tickets]
    ok = [(e, v) for e, v in good if v is not None and "ticket_id" in v]
    by_id: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for e, v in ok:
        by_id[v["ticket_id"]].append((e, v))

    cases: dict[str, list[tuple[dict, str]]] = {}  # case -> [(envelope, note)]

    def add(case: str, ticket_id: str, note: str) -> None:
        cases[case] = [(e, note) for e, _ in by_id[ticket_id]]

    def first(pred, label: str):
        for e, v in ok:
            if pred(e, v):
                return v
        raise SystemExit(f"fixture case not found: {label}")

    def has_str(v):
        return any(isinstance(ln["net_amount"], str) for ln in v["lines"])

    sale = lambda v: v.get("ticket_type") == "SALE"  # noqa: E731
    single = lambda v: len(by_id[v["ticket_id"]]) == 1  # noqa: E731

    add(
        "sale_float",
        first(
            lambda e, v: (
                sale(v)
                and single(v)
                and not has_str(v)
                and "channel" in v
                and all(ln["discount"] == 0 and ln["qty"] > 0 for ln in v["lines"])
            ),
            "sale_float",
        )["ticket_id"],
        "plain sale, float amounts, channel present",
    )
    add(
        "sale_str_amounts",
        first(lambda e, v: sale(v) and single(v) and has_str(v), "sale_str")["ticket_id"],
        "amounts published as strings",
    )
    add(
        "sale_online",
        first(lambda e, v: sale(v) and single(v) and v.get("channel") == "ONLINE", "online")["ticket_id"],
        "click & collect order",
    )
    add(
        "sale_no_channel",
        first(
            lambda e, v: sale(v) and single(v) and "channel" not in v and ts(v).date() < date(2026, 10, 7),
            "no_channel",
        )["ticket_id"],
        "no channel field (before click & collect)",
    )
    add(
        "sale_discount",
        first(
            lambda e, v: sale(v) and single(v) and any(float(ln["discount"]) > 0 for ln in v["lines"]),
            "discount",
        )["ticket_id"],
        "line with discount > 0",
    )
    add(
        "sale_with_customer",
        first(lambda e, v: sale(v) and single(v) and v["customer"] is not None, "customer")["ticket_id"],
        "carries customer email (PII, must never reach Snowflake)",
    )
    add(
        "sale_qty_zero",
        first(
            lambda e, v: (
                sale(v)
                and single(v)
                and any(ln["qty"] == 0 for ln in v["lines"])
                and any(ln["qty"] > 0 for ln in v["lines"])
            ),
            "qty0",
        )["ticket_id"],
        "one line with qty 0 next to real lines",
    )
    add(
        "return_pre_period",
        first(
            lambda e, v: (
                v.get("ticket_type") == "RETURN" and single(v) and "-PRE-" in v["original_ticket_id"]
            ),
            "return_pre",
        )["ticket_id"],
        "return of a ticket from before the dataset (PRE-)",
    )
    add(
        "return_of_known",
        first(
            lambda e, v: v.get("ticket_type") == "RETURN" and single(v) and v["original_ticket_id"] in by_id,
            "return_known",
        )["ticket_id"],
        "return whose original ticket is in the data",
    )
    add(
        "sale_saturday_mx",
        first(
            lambda e, v: (
                sale(v)
                and single(v)
                and v["store_code"].startswith("MX-")
                and ts(v).weekday() == 5
                and 14 <= ts(v).hour <= 22
            ),
            "sat_mx",
        )["ticket_id"],
        "Saturday sale: FX rate must come from the previous Friday",
    )
    add(
        "midnight_mx",
        first(
            lambda e, v: (
                sale(v)
                and single(v)
                and v["store_code"].startswith("MX-")
                and ts(v).hour <= 4
                and ts(v).day >= 2
                and ts(v).date() < date(2026, 11, 8)
            ),
            "midnight_mx",
        )["ticket_id"],
        "UTC date is the day after the local business date (Mexico UTC-6)",
    )
    add(
        "midnight_es_summer",
        first(
            lambda e, v: (
                sale(v)
                and single(v)
                and v["store_code"].startswith("ES-")
                and ts(v).hour >= 22
                and ts(v).date() < date(2026, 10, 24)
            ),
            "midnight_es_s",
        )["ticket_id"],
        "22:00-23:59 UTC in CEST (UTC+2) is already the next local day",
    )
    add(
        "midnight_es_winter",
        first(
            lambda e, v: (
                sale(v)
                and single(v)
                and v["store_code"].startswith("ES-")
                and ts(v).hour == 23
                and ts(v).date() > date(2026, 10, 26)
            ),
            "midnight_es_w",
        )["ticket_id"],
        "23:xx UTC in CET (UTC+1) is the next local day, 22:xx is not",
    )
    add(
        "sale_before_catalog_insert",
        first(
            lambda e, v: (
                sale(v)
                and single(v)
                and any(ln["qty"] > 0 and first_change[ln["sku"]] > ts(v) for ln in v["lines"])
            ),
            "late_catalog",
        )["ticket_id"],
        "a line sold BEFORE its SKU's first catalog insert arrived (late-arriving dimension): it must still be kept",
    )
    redelivery = next(
        (tid for tid, vs in by_id.items() if len(vs) == 2 and len({v["version"] for _, v in vs}) == 1), None
    )
    correction = next((tid for tid, vs in by_id.items() if {v["version"] for _, v in vs} == {1, 2}), None)
    if not redelivery or not correction:
        raise SystemExit("redelivery/correction case not found")
    add("redelivery_same_version", redelivery, "same ticket delivered twice with the same version")
    add(
        "correction_v2",
        correction,
        "version 2 corrects the price of version 1 (also: v1 and v2 published on different days)",
    )

    truncated = next(e for e in tickets if parse_value(e) is None)
    heartbeat = next(e for e, v in good if v is not None and "ticket_id" not in v)
    cases["malformed_json"] = [(truncated, "truncated JSON")]
    cases["heartbeat"] = [(heartbeat, "HEARTBEAT, not a ticket")]

    # Catalog: a SKU whose price changed and one whose family changed, each with sales before and after.
    sales_by_sku: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    for _e, v in ok:
        if sale(v) and single(v):
            for ln in v["lines"]:
                sales_by_sku[ln["sku"]].append((ts(v), v["ticket_id"]))
    history: dict[str, list[dict]] = defaultdict(list)
    for v in cat_vals:
        if v is not None:
            history[v["sku"]].append(v)

    def change_case(attr: str, label: str):
        for sku, hist in history.items():
            ordered = sorted(hist, key=lambda h: (h["changed_at"], h["seq"]))
            for prev, cur in zip(ordered, ordered[1:]):
                if (
                    cur["op"] == "U"
                    and prev.get("after")
                    and cur.get("after")
                    and prev["after"][attr] != cur["after"][attr]
                ):
                    at = datetime.fromisoformat(cur["changed_at"].replace("Z", "+00:00"))
                    before = [t for t in sales_by_sku.get(sku, []) if t[0] < at]
                    after = [t for t in sales_by_sku.get(sku, []) if t[0] >= at]
                    if before and after:
                        return sku, before[-1][1], after[0][1]
        raise SystemExit(f"catalog case not found: {label}")

    sku, b, a = change_case("list_price_eur", "price")
    add("price_change_before", b, f"sale of {sku} before its list price changed")
    add("price_change_after", a, f"sale of {sku} after its list price changed")
    sku, b, a = change_case("family", "family")
    add("family_change_before", b, f"sale of {sku} before its family changed")
    add("family_change_after", a, f"sale of {sku} after its family changed")

    region_store = None
    snaps = {
        p.stem: {s["store_code"]: s for s in json.loads(p.read_text())}
        for p in sorted((DATA / "stores").glob("*.json"))
    }
    for d0, d1 in zip(sorted(snaps), sorted(snaps)[1:]):
        for code, s in snaps[d1].items():
            if code in snaps[d0] and snaps[d0][code]["region"] != s["region"]:
                region_store = (code, d0, d1)
                break
        if region_store:
            break
    if not region_store:
        raise SystemExit("region change not found")
    code, d0, d1 = region_store
    add(
        "region_change_before",
        first(
            lambda e, v: (
                sale(v) and single(v) and v["store_code"] == code and ts(v).date() == date.fromisoformat(d0)
            ),
            "region_before",
        )["ticket_id"],
        f"{code} sale the day before its region changed ({d1})",
    )
    add(
        "region_change_after",
        first(
            lambda e, v: (
                sale(v) and single(v) and v["store_code"] == code and ts(v).date() == date.fromisoformat(d1)
            ),
            "region_after",
        )["ticket_id"],
        f"{code} sale the day its region changed",
    )

    # --- write pos_a
    written = []
    for case, envs in cases.items():
        for env, note in envs:
            written.append(
                {
                    "case": case,
                    "note": note,
                    "key": env["key"],
                    "headers": env["headers"],
                    "value": env["value"],
                }
            )
    (OUT / "pos_a" / "tickets.jsonl").write_text(
        "\n".join(json.dumps(w, ensure_ascii=False) for w in written) + "\n"
    )

    # --- catalog: full history of every SKU used by the tickets, plus one SKU with out-of-order seq and one deleted
    used = {
        ln["sku"]
        for case in cases.values()
        for env, _ in case
        if (v := parse_value(env)) and "lines" in v
        for ln in v["lines"]
    }
    ooo = next(
        (
            s
            for s, h in history.items()
            if [x["seq"] for x in sorted(h, key=lambda x: x["changed_at"])] != sorted(x["seq"] for x in h)
        ),
        None,
    )
    deleted = next((s for s, h in history.items() if any(x["op"] == "D" for x in h)), None)
    notes = {s: "used by a ticket" for s in used}
    if ooo:
        notes.setdefault(ooo, "seq order disagrees with changed_at order")
    if deleted:
        notes.setdefault(deleted, "ends with op D (after is null)")
    rows = []
    for env, v in zip(catalog, cat_vals):
        if v is not None and v["sku"] in notes:
            rows.append(
                {
                    "case": notes[v["sku"]],
                    "key": env["key"],
                    "headers": env["headers"],
                    "publish_date": env["publish_date"],
                    "value": env["value"],
                }
            )
    (OUT / "catalog" / "changes.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    )

    # --- stores: every store referenced by a ticket, for the days around each change
    stores_used = {
        v["store_code"]
        for case in cases.values()
        for env, _ in case
        if (v := parse_value(env)) and "store_code" in v
    }
    stores_used.add(code)
    days = sorted(snaps)
    changed_days = set()
    for d0_, d1_ in zip(days, days[1:]):
        if snaps[d0_] != snaps[d1_]:
            changed_days |= {d0_, d1_}
    keep_days = sorted(changed_days | {days[0], days[-1]})
    for d in keep_days:
        subset = [s for c, s in snaps[d].items() if c in stores_used]
        (OUT / "stores" / f"{d}.json").write_text(json.dumps(subset, indent=1, ensure_ascii=False) + "\n")

    shutil.copy(DATA / "fx" / "rates.json", OUT / "fx_rates.json")

    # --- pos_b: rows from a file before and a file after the v4.2 swap, plus dirty rows
    def pos_b(name: str, pre: bool) -> None:
        files = sorted((DATA / "exports" / "pos-b").glob("*.csv.gz"))
        files = [f for f in files if (f.name[:10] < "2026-10-12") == pre]
        src = files[len(files) // 2]
        with gzip.open(src, "rt", encoding="utf-8", newline="") as fh:
            rd = list(csv.DictReader(fh, delimiter=";"))
        picked = rd[:8]
        extra = [
            next(r for r in rd if r["qty"] == "0"),
            next(r for r in rd if r["qty"].startswith("-")),
            next(
                r
                for r in rd
                if "," in r["net_amount"] and r["qty"] not in ("0",) and not r["qty"].startswith("-")
            ),
            next(
                r
                for r in rd
                if "." in r["net_amount"] and r["qty"] not in ("0",) and not r["qty"].startswith("-")
            ),
            next(r for r in rd if r["local_datetime"][:10] != src.name[:10]),
        ]
        seen = defaultdict(list)
        for r in rd:
            seen[(r["ticket_id"], r["line_no"])].append(r)
        dup = next((rs for rs in seen.values() if len(rs) > 1), None)
        rows = picked + extra + (dup or [])
        with (OUT / "pos_b" / name).open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rd[0].keys()), delimiter=";", lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    pos_b("export_before_v42.csv", True)
    pos_b("export_after_v42.csv", False)

    lines = [
        "# Test fixtures",
        "",
        "Generated by `scripts/make_fixtures.py` from the development dataset. Do not edit by hand;",
        "re-run the script. Cases are found by predicate, so they survive a change of dataset.",
        "",
        "## pos_a/tickets.jsonl",
        "",
        "One Kafka envelope per line (`key`, `headers`, `value` as text, `case`, `note`).",
        "",
        "| case | messages | note |",
        "|---|---|---|",
    ]
    for case, envs in cases.items():
        lines.append(f"| `{case}` | {len(envs)} | {envs[0][1]} |")
    lines += [
        "",
        "## catalog/changes.jsonl",
        "",
        "Full history of every SKU used by the tickets, in publish order, plus one SKU whose `seq` order",
        "disagrees with `changed_at` and one that ends in a delete.",
        "",
        "## stores/*.json",
        "",
        "Daily snapshots (only the stores used by the tickets) for the first and last day and around each change.",
        "",
        "## fx_rates.json",
        "",
        "The full rate list: weekdays only, GBP and MXN.",
        "",
        "## pos_b/*.csv",
        "",
        "Rows of one export before and one after the TPV v4.2 update (2026-10-12), which swaps",
        "`gross_amount` and `net_amount`. Includes a qty 0 row, a return, comma and dot decimals, a row dated outside",
        "its file and a duplicated (ticket, line).",
        "",
    ]
    (OUT / "readme.md").write_text("\n".join(lines))
    print(
        f"{len(written)} ticket messages in {len(cases)} cases; {len(rows)} catalog messages; stores {len(stores_used)}; days {keep_days}"
    )


if __name__ == "__main__":
    main()
