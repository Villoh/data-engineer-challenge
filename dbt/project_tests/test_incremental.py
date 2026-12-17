"""Which models are incremental and how: read from the parsed project, offline.

Aggregates, dimensions, FX and every other model stay full rebuilds on purpose (see docs/incrementalidad.md).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_project import parse

INCREMENTAL = {"stg_pos_a_lines", "stg_pos_b_lines", "fct_sales_line"}


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        manifest = parse(tmp_path_factory.mktemp("dbt"), mp, "")
    finally:
        mp.undo()
    return {n.name: n for n in manifest.nodes.values() if n.resource_type == "model"}


def test_exactly_the_planned_models_are_incremental(models):
    assert {name for name, node in models.items() if node.config.materialized == "incremental"} == INCREMENTAL


@pytest.mark.parametrize("name", sorted(INCREMENTAL))
def test_incremental_models_delete_what_they_replace_and_accept_new_columns(models, name):
    config = models[name].config
    assert config.incremental_strategy == "delete+insert"
    assert config.on_schema_change == "append_new_columns"


def test_the_keys_are_the_grain_of_each_model(models):
    assert list(models["stg_pos_a_lines"].config.unique_key) == ["ticket_id", "line_no"]
    assert list(models["stg_pos_b_lines"].config.unique_key) == ["ticket_id", "line_no"]
    assert models["fct_sales_line"].config.unique_key == "line_key"


@pytest.mark.parametrize("name", sorted(INCREMENTAL))
def test_tombstones_are_removed_after_the_insert(models, name):
    # A key to remove is inserted as _deleted = true (delete+insert replaces its old row), then deleted.
    hooks = " ".join(h.sql for h in models[name].config.post_hook).lower()
    assert "delete from" in hooks and "_deleted" in hooks


def test_the_rest_stays_a_full_rebuild(models):
    for name in ("agg_store_day", "agg_model_country_day", "dim_store", "dim_product", "fct_fx_rate"):
        assert models[name].config.materialized == "table", name


def test_the_lookback_has_a_default_so_a_bare_dbt_run_works(models):
    project = Path(__file__).resolve().parents[1] / "dbt_project.yml"
    assert "incremental_lookback_hours" in project.read_text()


def test_the_serving_objects_keep_exactly_the_contract_columns(models):
    # Bookkeeping columns live in silver and the fact, never in what the API and the evaluator read.
    for name in ("v_sales_lines", "agg_store_day", "agg_model_country_day"):
        columns = set(models[name].columns)
        assert not any(c.startswith("_") for c in columns), name
