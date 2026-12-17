"""run(args) of the deploy, backfill and run-day commands: wiring, exit codes and cleanup."""

from __future__ import annotations

import logging
import os

import pytest

from retail.config import ConfigError
from retail.entrypoints.cli import build_parser
from retail.entrypoints.pipeline import Wiring, _wiring_from_env, run
from retail.ports.source import SourceUnavailableError
from tests.application.ingest.world import Boom, RecordingTransformer, World, d


@pytest.fixture
def world() -> World:
    return World()


def wiring(world: World, **overrides) -> Wiring:
    parts = {
        "source": lambda: world.source,
        "stream": lambda: world.stream,
        "warehouse": lambda: world.warehouse,
        "transformer": lambda: world.transformer,
    }
    return Wiring(**{**parts, **overrides})


def parse(*argv: str):
    return build_parser().parse_args(argv)


def not_needed():
    raise AssertionError("built although the command does not use it")


def test_deploy_needs_only_the_warehouse_and_the_transformer(world):
    code = run(parse("deploy"), wiring=wiring(world, source=not_needed, stream=not_needed))

    assert code == 0
    assert world.steps() == ["ensure", "build"]


def test_run_day_integrates_up_to_the_date_and_closes_the_stream(world):
    code = run(parse("run-day", "--date", "2026-10-06"), wiring=wiring(world))

    assert code == 0
    (record,) = world.warehouse.runs
    assert (record.kind, record.status, record.to_date) == ("run-day", "SUCCESS", d(6))
    assert world.stream.closed


def test_backfill_passes_its_range(world):
    code = run(parse("backfill", "--from", "2026-10-01", "--to", "2026-10-03"), wiring=wiring(world))

    assert code == 0
    (record,) = world.warehouse.runs
    assert (record.kind, record.from_date, record.to_date) == ("backfill", d(1), d(3))


def test_an_unavailable_source_exits_non_zero_after_recording_the_failure(world):
    world.source.fail = SourceUnavailableError("retries exhausted")

    code = run(parse("run-day", "--date", "2026-10-06"), wiring=wiring(world))

    assert code == 1
    assert [r.status for r in world.warehouse.runs] == ["FAILED"]
    assert world.stream.closed


def test_an_unexpected_error_surfaces_after_recording_the_failure_and_closing_the_stream(world):
    world.transformer.fail = Boom("dbt failed")

    with pytest.raises(Boom):
        run(parse("run-day", "--date", "2026-10-06"), wiring=wiring(world))

    assert [r.status for r in world.warehouse.runs] == ["FAILED"]
    assert world.stream.closed


def test_the_warehouse_session_is_released_after_every_command(world):
    run(parse("deploy"), wiring=wiring(world))
    assert world.warehouse.closed == 1

    run(parse("run-day", "--date", "2026-10-06"), wiring=wiring(world))
    assert world.warehouse.closed == 2


def test_the_warehouse_session_is_released_when_the_run_fails(world):
    world.source.fail = SourceUnavailableError("retries exhausted")
    run(parse("run-day", "--date", "2026-10-06"), wiring=wiring(world))
    assert world.warehouse.closed == 1

    world.source.fail = None
    world.transformer.fail = Boom("dbt failed")
    with pytest.raises(Boom):
        run(parse("backfill", "--from", "2026-10-01", "--to", "2026-10-03"), wiring=wiring(world))
    assert world.warehouse.closed == 2


SNOWFLAKE_ENV = {
    "SNOWFLAKE_ACCOUNT": "acme-xy123",
    "SNOWFLAKE_USER": "RETAIL",
    "SNOWFLAKE_PRIVATE_KEY_PATH": "/run/secrets/key.p8",
    "SNOWFLAKE_ROLE": "RETAIL_ROLE",
    "SNOWFLAKE_WAREHOUSE": "RETAIL_WH",
    "SNOWFLAKE_DATABASE": "RETAIL_DB",
    "SNOWFLAKE_SCHEMA_PREFIX": "T_",
}


def clean_env(monkeypatch, **env: str) -> None:
    for name in list(os.environ):
        if name.startswith(("SNOWFLAKE_", "SOURCE_", "KAFKA_")):
            monkeypatch.delenv(name)
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def test_the_default_wiring_deploys_with_only_the_snowflake_settings(world, monkeypatch):
    clean_env(monkeypatch, **SNOWFLAKE_ENV)  # no source and no Kafka settings
    seen = []
    monkeypatch.setattr(
        "retail.infrastructure.snowflake.warehouse_writer.snowflake_warehouse",
        lambda settings: seen.append(settings) or world.warehouse,
    )
    monkeypatch.setattr("retail.infrastructure.dbt.DbtTransformer", lambda **options: world.transformer)

    assert run(parse("deploy")) == 0

    assert world.steps() == ["ensure", "build"]
    assert seen[0].schema_prefix == "T_"


def test_the_default_wiring_reports_missing_snowflake_settings(monkeypatch):
    clean_env(monkeypatch)

    assert run(parse("deploy")) == 2


def test_our_logs_are_info_but_the_libraries_stay_quiet(world):
    logging.getLogger("retail").setLevel(logging.NOTSET)

    run(parse("deploy"), wiring=wiring(world))

    # The Snowflake driver logs every query at INFO: only our own loggers are lowered to INFO.
    assert logging.getLogger("retail").level == logging.INFO
    assert logging.getLogger("snowflake.connector").getEffectiveLevel() >= logging.WARNING


def test_missing_configuration_exits_with_the_usage_code(world):
    def missing():
        raise ConfigError("Missing required environment variable SNOWFLAKE_ACCOUNT")

    assert run(parse("deploy"), wiring=wiring(world, warehouse=missing)) == 2


# --- deploy always rebuilds; the other commands follow DBT_FULL_REFRESH ---


@pytest.fixture
def no_dbt_env(monkeypatch):
    for name in ("DBT_INCREMENTAL", "DBT_FULL_REFRESH", "DBT_LOOKBACK_HOURS"):
        monkeypatch.delenv(name, raising=False)


def test_deploy_rebuilds_everything_whatever_the_environment_says(no_dbt_env):
    wiring = _wiring_from_env()
    assert wiring.deploy_transformer is not None
    assert wiring.deploy_transformer().full_refresh is True


def test_run_day_and_backfill_rebuild_everything_by_default(no_dbt_env):
    assert _wiring_from_env().transformer().full_refresh is True


def test_the_environment_opts_run_day_into_the_incremental_build(no_dbt_env, monkeypatch):
    monkeypatch.setenv("DBT_INCREMENTAL", "1")
    assert _wiring_from_env().transformer().full_refresh is False


def test_a_full_refresh_can_still_be_forced_when_incremental_is_on(no_dbt_env, monkeypatch):
    monkeypatch.setenv("DBT_INCREMENTAL", "1")
    monkeypatch.setenv("DBT_FULL_REFRESH", "1")
    assert _wiring_from_env().transformer().full_refresh is True


def test_the_lookback_reaches_the_transformer(no_dbt_env, monkeypatch):
    monkeypatch.setenv("DBT_LOOKBACK_HOURS", "12")
    assert _wiring_from_env().transformer()._lookback_hours == 12


def test_deploy_uses_the_full_transformer_and_run_day_the_other(world):
    full = RecordingTransformer(world.trace)
    run(parse("deploy"), wiring=wiring(world, deploy_transformer=lambda: full))
    assert full.builds == 1 and world.transformer.builds == 0

    run(parse("run-day", "--date", "2026-10-06"), wiring=wiring(world, deploy_transformer=not_needed))
    assert world.transformer.builds == 1
