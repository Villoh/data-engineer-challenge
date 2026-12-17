"""deploy, backfill and run-day with every port faked (see world.py). Dates are Oct 2026."""

from __future__ import annotations

from datetime import date

import pytest

from retail.application.ingest.pipeline import backfill, deploy, run_day
from retail.ports.source import SourceUnavailableError
from tests.application.ingest.world import START_OF_TIME, Boom, World, d, ticking


@pytest.fixture
def world() -> World:
    return World()


# --- deploy --------------------------------------------------------------------------------------


def test_deploy_creates_the_objects_then_builds_the_views_and_is_repeatable(world):
    deploy(world.warehouse, world.transformer)
    deploy(world.warehouse, world.transformer)

    assert world.steps() == ["ensure", "build", "ensure", "build"]


# --- backfill ------------------------------------------------------------------------------------


def test_backfill_runs_every_step_in_order_and_records_the_run(world):
    run = backfill(**world.deps, from_date=d(1), to_date=d(30), now=ticking())

    assert world.steps() == ["stores", "fx", "totals", "exports", "kafka", "build", "record"]
    assert world.warehouse.runs == [run]
    assert (run.kind, run.status, run.from_date, run.to_date) == ("backfill", "SUCCESS", d(1), d(30))
    assert run.run_id
    assert run.started_at == START_OF_TIME
    assert run.started_at < run.finished_at


def test_the_newest_day_is_the_one_before_the_clock_and_the_clock_never_moves(world):
    run = backfill(**world.deps, from_date=d(1), to_date=d(30))

    assert run.last_business_date == d(6)
    assert max(world.days_asked("stores")) == d(6)
    assert max(world.days_asked("totals")) == d(6)
    assert world.source.as_of == d(7)


def test_nothing_published_yet_is_a_successful_run_without_loads(world):
    world.source.as_of = d(1)

    run = backfill(**world.deps, from_date=d(1), to_date=d(5))

    assert run.status == "SUCCESS"
    assert run.last_business_date is None
    assert world.steps() == ["kafka", "build", "record"]


def test_days_the_source_has_no_data_for_are_skipped_not_fatal(world):
    world.source.as_of = d(20)

    run = backfill(**world.deps, from_date=d(1), to_date=d(30))

    assert run.status == "SUCCESS"
    assert {r["SNAPSHOT_DATE"] for r in world.warehouse.rows("STORE_SNAPSHOTS")} == {
        d(1),
        d(15),
        d(16),
        d(18),
        d(19),
    }


# --- failures ------------------------------------------------------------------------------------


def test_a_failing_build_records_a_failed_run_and_raises(world):
    world.transformer.fail = Boom("dbt failed")

    with pytest.raises(Boom):
        backfill(**world.deps, from_date=d(1), to_date=d(30), now=ticking())

    (run,) = world.warehouse.runs
    assert (run.kind, run.status, run.last_business_date) == ("backfill", "FAILED", None)
    assert run.started_at < run.finished_at
    assert world.warehouse.last_successful_run() is None


def test_a_failing_source_stops_the_run_before_kafka_and_the_build(world):
    world.source.fail = SourceUnavailableError("retries exhausted")

    with pytest.raises(SourceUnavailableError):
        run_day(**world.deps, day=d(6))

    assert [run.status for run in world.warehouse.runs] == ["FAILED"]
    assert "kafka" not in world.steps()
    assert "build" not in world.steps()


# --- run-day -------------------------------------------------------------------------------------


def test_repeating_a_run_day_loads_nothing_from_the_source(world):
    run_day(**world.deps, day=d(6))
    rows_before = {table: list(rows) for table, rows in world.warehouse.tables.items()}
    world.trace.clear()

    run = run_day(**world.deps, day=d(6))

    assert world.steps() == ["kafka", "build", "record"]
    assert {table: list(rows) for table, rows in world.warehouse.tables.items()} == rows_before
    assert (run.status, run.last_business_date) == ("SUCCESS", d(6))


def test_the_next_day_loads_only_that_day(world):
    run_day(**world.deps, day=d(6))
    world.source.as_of = d(8)
    world.trace.clear()

    run = run_day(**world.deps, day=d(7))

    assert world.days_asked("stores") == [d(7)]
    assert world.days_asked("totals") == [d(7)]
    assert world.asked("exports")[0] == (d(7), d(7))
    assert world.asked("fx") == [(date(2026, 9, 27), d(7))]
    assert run.last_business_date == d(7)


def test_a_failed_run_does_not_move_the_start_of_the_next_one(world):
    run_day(**world.deps, day=d(6))
    world.source.as_of = d(9)
    world.transformer.fail = Boom("dbt failed")
    with pytest.raises(Boom):
        run_day(**world.deps, day=d(8))
    world.transformer.fail = None
    world.trace.clear()

    run = run_day(**world.deps, day=d(8))

    assert world.days_asked("stores") == [d(7), d(8)]
    assert run.last_business_date == d(8)
