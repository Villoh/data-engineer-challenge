"""The dbt project parses offline and puts every object in the schema the prefix asks for.

`dbt parse` needs no connection, so these run without Snowflake. Run with `uv run pytest dbt/project_tests`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from dbt.cli.main import dbtRunner

DBT_DIR = Path(__file__).resolve().parents[1]
BRONZE_SOURCES = {
    "pos_a_messages",
    "catalog_messages",
    "pos_b_lines",
    "store_snapshots",
    "fx_rates",
    "control_totals",
    "rejects",
}


def parse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prefix: str):
    for name in ("ACCOUNT", "USER", "PRIVATE_KEY_PATH", "ROLE", "WAREHOUSE", "DATABASE"):
        monkeypatch.setenv(f"SNOWFLAKE_{name}", "dummy")
    monkeypatch.setenv("SNOWFLAKE_SCHEMA_PREFIX", prefix)
    result = dbtRunner().invoke(
        [
            "parse",
            "--project-dir",
            str(DBT_DIR),
            "--profiles-dir",
            str(DBT_DIR),
            "--target-path",
            str(tmp_path / "target"),
            "--log-path",
            str(tmp_path / "logs"),
        ]
    )
    if not result.success:
        raise AssertionError(f"dbt parse failed: {result.exception}")
    return result.result


@pytest.mark.parametrize("prefix", ["", "DOMAIN_"])
def test_sources_live_in_the_prefixed_bronze_schema(tmp_path, monkeypatch, prefix) -> None:
    manifest = parse(tmp_path, monkeypatch, prefix)
    sources = {s.name: s.schema for s in manifest.sources.values()}
    assert set(sources) == BRONZE_SOURCES
    assert set(sources.values()) == {f"{prefix}BRONZE"}


@pytest.mark.parametrize("prefix", ["", "DOMAIN_"])
def test_models_live_in_the_prefixed_layer_schema(tmp_path, monkeypatch, prefix) -> None:
    manifest = parse(tmp_path, monkeypatch, prefix)
    layer_of = {"silver": "SILVER", "gold": "GOLD"}
    for node in manifest.nodes.values():
        if node.resource_type == "model":
            folder = Path(node.original_file_path).parts[1]
            assert node.schema == f"{prefix}{layer_of[folder]}", node.unique_id


def test_dbt_uses_key_pair_auth_from_the_environment() -> None:
    profile = yaml.safe_load((DBT_DIR / "profiles.yml").read_text())
    output = next(iter(profile["retail"]["outputs"].values()))
    assert "password" not in output
    assert "SNOWFLAKE_PRIVATE_KEY_PATH" in output["private_key_path"]
