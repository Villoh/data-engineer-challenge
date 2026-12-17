"""scripts/e2e.sh run for real against a fake source and stub make/docker/uv. Never starts the real e2e."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.scripts.support import (
    PERIOD,
    SECRET,
    Harness,
    fake_source,
    free_url,
    reconcile_report,
)


@pytest.fixture
def harness(tmp_path) -> Harness:
    return Harness(tmp_path)


def day(offset: int) -> str:
    return (PERIOD[0] + timedelta(days=offset)).isoformat()


def run_allowing_existing(harness, source, *args, **env):
    return harness.run(*args, E2E_SOURCE_URL=source.url, E2E_ALLOW_EXISTING="1", **env)


# --- it never touches a source that is already running ---


def test_it_refuses_when_something_already_answers_on_the_source_port(harness):
    with fake_source() as source:
        result = harness.run(E2E_SOURCE_URL=source.url)

    assert result.returncode == 3
    assert "E2E_ALLOW_EXISTING" in result.stderr
    assert source.puts == []  # the clock was not touched
    assert source.keys == []  # nor was the source even queried
    assert harness.calls() == []  # no make, no docker, no uv


# --- --dry-run only prints ---


def test_dry_run_prints_the_plan_from_the_manifest_and_touches_nothing(harness):
    result = harness.run("--dry-run", "--days", "2", E2E_SOURCE_URL=free_url())

    assert result.returncode == 0, result.stderr
    assert harness.calls() == []
    for expected in (
        "make source",
        "make deploy",
        "make stream",
        f"make run-day DATE={day(0)}",
        f"make run-day DATE={day(1)}",
        "make reconcile",
        "make stop",
        f"PUT /admin/clock as_of={day(1)}",
        "SNOWFLAKE_SCHEMA_PREFIX=ci4242_",
    ):
        assert expected in result.stdout, expected
    assert f"make run-day DATE={day(2)}" not in result.stdout
    assert SECRET not in result.stdout + result.stderr


def test_dry_run_with_a_busy_source_says_a_real_run_would_refuse(harness):
    with fake_source() as source:
        result = harness.run("--dry-run", E2E_SOURCE_URL=source.url)

    assert result.returncode == 0
    assert "would refuse" in result.stdout.lower()
    assert source.puts == [] and harness.calls() == []


@pytest.mark.parametrize(
    ("args", "env"),
    [
        (("--dry-run", "--days", "abc"), {}),
        ((), {"SNOWFLAKE_ACCOUNT": ""}),
        ((), {"E2E_RUN_ID": "x; drop"}),
    ],
)
def test_bad_usage_or_configuration_is_refused_before_anything_runs(harness, args, env):
    assert harness.run(*args, E2E_SOURCE_URL=free_url(), **env).returncode == 2
    assert harness.calls() == []


# --- the run, with an existing source allowed ---


def test_the_days_are_integrated_in_order_moving_the_clock_one_day_each_time(harness):
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "3")

    assert result.returncode == 0, result.stdout + result.stderr
    calls = harness.calls()
    assert calls[:2] == ["make deploy", "make stream"]
    run_days = [c for c in calls if c.startswith("make run-day")]
    assert run_days == [f"make run-day DATE={day(i)}" for i in range(3)]
    assert source.puts == [PERIOD[0] + timedelta(days=i + 1) for i in range(3)]
    assert calls.index("make reconcile") > calls.index(f"make run-day DATE={day(2)}")
    # an existing source is neither started nor taken down
    assert "make source" not in calls
    assert not any(c.startswith("docker compose") and "down" in c for c in calls)
    assert SECRET not in result.stdout + result.stderr + harness.log.read_text()


@pytest.mark.parametrize(
    ("fail", "env"),
    [
        ("make reconcile", {}),
        (None, {"E2E_TIMEOUT_S": "1", "E2E_POLL_S": "0.1"}),  # a stream that never catches up
    ],
)
def test_it_always_cleans_up_only_the_ci_schemas_of_this_run(harness, fail, env):
    if fail is None:
        harness.metrics.write_text("retail_stream_caught_up 0.0\nretail_stream_enriched_total 1.0\n")
    else:
        env = {"E2E_STUB_FAIL": fail}
        harness.report.write_text(reconcile_report(PERIOD[0] - timedelta(days=1), 3))  # would be code 4
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "1", **env)

    assert result.returncode not in (0, 4)  # a failing reconcile keeps its own code
    assert "make stop" in harness.calls()
    [drop] = [line for line in harness.raw_calls() if "e2e_drop_schemas.py" in line]
    assert "prefix=ci4242_" in drop
    if fail != "make reconcile":
        assert "make reconcile" not in harness.calls()


def test_a_fresh_kit_is_started_with_the_clock_at_the_first_dataset_day_and_taken_down_after(harness):
    result = harness.run(E2E_SOURCE_URL=free_url(), E2E_TIMEOUT_S="1", E2E_POLL_S="0.1")

    assert result.returncode != 0  # nothing ever answers on that port
    raw = harness.raw_calls()
    [source] = [line for line in raw if line.startswith("make source")]
    assert f"clock={day(0)}" in source
    assert any(line.startswith("docker compose") and " down" in line.split(" | ")[0] for line in raw)
    assert "make deploy" not in harness.calls()  # it never got that far


def test_cleanup_mode_stops_the_app_and_drops_the_schemas_without_running_anything_else(harness):
    result = harness.run("--cleanup")

    assert result.returncode == 0, result.stderr
    calls = harness.calls()
    assert "make stop" in calls
    assert any("e2e_drop_schemas.py" in c for c in calls)
    assert not any(c.startswith(("make deploy", "make stream", "make source", "make run-day")) for c in calls)


# --- a green reconcile that compared nothing is a failure ---


@pytest.mark.parametrize(
    "report",
    [
        reconcile_report(PERIOD[0] - timedelta(days=1), 3),  # every day newer than settled_until
        "RESULT: OK\n",  # a report in another shape
    ],
)
def test_a_reconcile_that_exits_zero_but_compared_nothing_settled_fails_with_code_4(harness, report):
    harness.report.write_text(report)
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "3")

    assert result.returncode == 4
    assert "make stop" in harness.calls()  # cleanup still runs


def test_a_report_with_settled_days_passes(harness):
    harness.report.write_text(reconcile_report(PERIOD[0], 3))  # exactly the first day is settled
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "3")
    assert result.returncode == 0, result.stdout + result.stderr
