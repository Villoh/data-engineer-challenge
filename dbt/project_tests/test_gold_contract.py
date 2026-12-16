"""The serving objects declare exactly the columns of contracts/contract.json and docs/referencia/gold.md.

Offline: reads the parsed manifest. The same contract is checked against Snowflake by the dbt test
assert_gold_serving_contract.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_project import parse

ROOT = Path(__file__).resolve().parents[2]
GOLD_MD = {
    "agg_store_day": (
        "table",
        "store_code business_date tickets sales_units sales_net_local sales_net_eur "
        "returns_units returns_net_local returns_net_eur",
    ),
    "agg_model_country_day": (
        "table",
        "country_code model_code model_name family business_date units sales_net_eur",
    ),
    "v_store_current": ("view", "store_code country_code currency region"),
}


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    with pytest.MonkeyPatch.context() as monkeypatch:
        manifest = parse(tmp_path_factory.mktemp("dbt"), monkeypatch, "")
    return {n.name: n for n in manifest.nodes.values() if n.resource_type == "model"}


def test_v_sales_lines_is_a_view_with_the_contract_columns(models) -> None:
    contract = json.loads((ROOT / "contracts" / "contract.json").read_text())
    node = models["v_sales_lines"]
    assert node.config.materialized == "view"
    assert list(node.columns) == [c.lower() for c in contract["objects"]["V_SALES_LINES"]]


@pytest.mark.parametrize("name", GOLD_MD)
def test_serving_object_matches_docs_gold_md(models, name) -> None:
    materialized, columns = GOLD_MD[name]
    assert models[name].config.materialized == materialized
    assert list(models[name].columns) == columns.split()
