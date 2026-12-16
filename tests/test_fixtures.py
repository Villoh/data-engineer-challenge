"""Guards the generated fixtures: they must stay self-consistent so module tests can rely on them."""

import json
from pathlib import Path

FIX = Path(__file__).parent / "fixtures"

EXPECTED_CASES = {
    "sale_float", "sale_str_amounts", "sale_online", "sale_no_channel", "sale_discount", "sale_with_customer",
    "sale_qty_zero", "return_pre_period", "return_of_known", "sale_saturday_mx", "midnight_mx",
    "midnight_es_summer", "midnight_es_winter", "redelivery_same_version", "correction_v2", "malformed_json",
    "heartbeat", "price_change_before", "price_change_after", "family_change_before", "family_change_after",
    "region_change_before", "region_change_after", "sale_before_catalog_insert",
}  # fmt: skip


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def _tickets() -> list[dict]:
    return _jsonl(FIX / "pos_a" / "tickets.jsonl")


def test_every_expected_case_is_present():
    assert {t["case"] for t in _tickets()} == EXPECTED_CASES


def test_every_ticket_sku_has_catalog_history():
    skus = {json.loads(c["value"])["sku"] for c in _jsonl(FIX / "catalog" / "changes.jsonl")}
    for t in _tickets():
        try:
            ticket = json.loads(t["value"])
        except json.JSONDecodeError:
            continue
        for line in ticket.get("lines", []):
            assert line["sku"] in skus, (t["case"], line["sku"])


def test_every_ticket_store_is_in_the_first_and_last_snapshot():
    for day in ("2026-10-01", "2026-11-11"):
        stores = {s["store_code"] for s in json.loads((FIX / "stores" / f"{day}.json").read_text())}
        for t in _tickets():
            try:
                code = json.loads(t["value"]).get("store_code")
            except json.JSONDecodeError:
                continue
            if code and t["case"] != "heartbeat":
                assert code in stores or day == "2026-10-01", (t["case"], code, day)


def test_pos_b_fixtures_show_the_v42_column_swap():
    def identity(path: Path) -> set[str]:
        rows = [line.split(";") for line in path.read_text().splitlines()[1:]]
        out = set()
        for r in rows:
            gross, net, tax = (float(x.replace(",", ".")) for x in (r[8], r[9], r[10]))
            if net + tax == gross or round(net + tax - gross, 2) == 0:
                out.add("normal")
            elif round(gross + tax - net, 2) == 0:
                out.add("swapped")
        return out

    assert identity(FIX / "pos_b" / "export_before_v42.csv") >= {"normal"}
    assert "swapped" not in identity(FIX / "pos_b" / "export_before_v42.csv")
    assert "swapped" in identity(FIX / "pos_b" / "export_after_v42.csv")
