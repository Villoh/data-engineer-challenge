"""run(args) of the deploy, backfill and run-day commands: wiring, exit codes and cleanup."""

from __future__ import annotations

import pytest

from retail.config import ConfigError
from retail.entrypoints.cli import Wiring, run
from retail.entrypoints.main import build_parser
from retail.ports.source import SourceUnavailableError
from tests.usecases.ingest.world import Boom, World, d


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


def test_missing_configuration_exits_with_the_usage_code(world):
    def missing():
        raise ConfigError("Missing required environment variable SNOWFLAKE_ACCOUNT")

    assert run(parse("deploy"), wiring=wiring(world, warehouse=missing)) == 2
