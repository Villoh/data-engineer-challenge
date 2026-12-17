"""Which models are incremental and how: read from the parsed project, offline.

Aggregates, dimensions, FX and every other model stay full rebuilds on purpose (see docs/incrementalidad.md).
"""

from __future__ import annotations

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


def test_only_the_planned_models_are_incremental_and_the_rest_is_a_full_rebuild(models):
    kinds = {name: node.config.materialized for name, node in models.items()}
    assert {name for name, kind in kinds.items() if kind == "incremental"} == INCREMENTAL
    for name in ("agg_store_day", "agg_model_country_day", "dim_store", "dim_product", "fct_fx_rate"):
        assert kinds[name] == "table", name


@pytest.mark.parametrize("name", sorted(INCREMENTAL))
def test_incremental_models_replace_by_key_and_remove_tombstones_after_the_insert(models, name):
    config = models[name].config
    assert config.incremental_strategy == "delete+insert"
    assert config.on_schema_change == "append_new_columns"
    # A key to remove is inserted as _deleted = true (delete+insert replaces its old row), then deleted.
    hooks = " ".join(h.sql for h in config.post_hook).lower()
    assert "delete from" in hooks and "_deleted" in hooks
    key = config.unique_key
    assert ([key] if isinstance(key, str) else list(key)) == (
        ["line_key"] if name == "fct_sales_line" else ["ticket_id", "line_no"]
    )


def test_the_serving_objects_keep_exactly_the_contract_columns(models):
    # Bookkeeping columns live in silver and the fact, never in what the API and the evaluator read.
    for name in ("v_sales_lines", "agg_store_day", "agg_model_country_day"):
        assert not any(c.startswith("_") for c in models[name].columns), name
