"""scripts/e2e.sh run for real against a fake source and stub make/docker/uv. Never starts the real e2e."""

from __future__ import annotations

import re
import subprocess
from datetime import timedelta

import pytest

from retail.entrypoints.cli import build_parser
from tests.scripts.support import (
    PERIOD,
    ROOT,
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


# --- the script is well formed ---


def test_the_script_is_valid_bash_and_executable():
    path = ROOT / "scripts" / "e2e.sh"
    assert subprocess.run(["bash", "-n", str(path)], check=False).returncode == 0
    assert path.stat().st_mode & 0o111


# --- --dry-run only prints ---


def test_dry_run_prints_the_plan_and_calls_nothing(harness):
    result = harness.run("--dry-run", "--days", "2", E2E_SOURCE_URL=free_url())

    assert result.returncode == 0, result.stderr
    assert harness.calls() == []
    out = result.stdout
    for expected in (
        "make source",
        "make deploy",
        "make stream",
        f"make run-day DATE={day(0)}",
        f"make run-day DATE={day(1)}",
        "make reconcile",
        "make stop",
    ):
        assert expected in out, expected
    assert f"make run-day DATE={day(2)}" not in out
    assert f"PUT /admin/clock as_of={day(1)}" in out  # the dates come from the manifest, not from the script
    assert f"SOURCE_CLOCK={day(0)}" in out


def test_dry_run_uses_the_unique_prefixes_and_never_prints_a_secret(harness):
    result = harness.run("--dry-run", E2E_SOURCE_URL=free_url())

    assert "SNOWFLAKE_SCHEMA_PREFIX=ci4242_" in result.stdout
    assert "KAFKA_GROUP_PREFIX=ci4242_" in result.stdout
    assert SECRET not in result.stdout + result.stderr


def test_dry_run_with_the_source_port_busy_still_prints_and_says_a_real_run_would_refuse(harness):
    with fake_source() as source:
        result = harness.run("--dry-run", E2E_SOURCE_URL=source.url)

    assert result.returncode == 0
    assert "would refuse" in result.stdout.lower()
    assert source.puts == []
    assert harness.calls() == []


def test_the_default_number_of_days_leaves_settled_days_to_compare(harness):
    # reconcile's own default: days that are not newer than as_of minus this are settled
    settle = build_parser().parse_args(["reconcile"]).settle_days
    result = harness.run("--dry-run", E2E_SOURCE_URL=free_url())

    assert result.stdout.count("make run-day") == settle + 3
    assert "smoke" not in result.stderr.lower()  # no warning: the default run is long enough


def test_e2e_days_from_the_environment_and_the_flag_wins(harness):
    env = harness.run("--dry-run", E2E_SOURCE_URL=free_url(), E2E_DAYS="5")
    flag = harness.run("--dry-run", "--days", "2", E2E_SOURCE_URL=free_url(), E2E_DAYS="5")
    assert (env.stdout.count("make run-day"), flag.stdout.count("make run-day")) == (5, 2)


@pytest.mark.parametrize("days", ["0", "abc", "-3"])
def test_a_bad_number_of_days_is_a_usage_error(harness, days):
    result = harness.run("--dry-run", "--days", days, E2E_SOURCE_URL=free_url())
    assert result.returncode == 2
    assert "E2E_DAYS" in result.stderr or "--days" in result.stderr


def test_a_short_smoke_run_warns_that_reconcile_will_have_nothing_settled_to_compare(harness):
    result = harness.run("--dry-run", "--days", "3", E2E_SOURCE_URL=free_url())
    assert "settled" in (result.stderr).lower()
    assert "smoke" in result.stderr.lower()


def test_an_unknown_flag_is_a_usage_error(harness):
    assert harness.run("--nope").returncode == 2


# --- safety: it never touches a source that is already running ---


def test_it_refuses_when_something_already_answers_on_the_source_port(harness):
    with fake_source() as source:
        result = harness.run(E2E_SOURCE_URL=source.url)

    assert result.returncode == 3
    assert "E2E_ALLOW_EXISTING" in result.stderr
    assert source.puts == []  # the clock was not touched
    assert source.keys == []  # nor was the source even queried
    assert harness.calls() == []  # no make, no docker, no uv


def test_it_refuses_before_checking_anything_else(harness):
    with fake_source() as source:
        result = harness.run(E2E_SOURCE_URL=source.url, SNOWFLAKE_ACCOUNT="")
    assert result.returncode == 3


def test_missing_snowflake_configuration_is_reported_by_name_before_anything_runs(harness):
    result = harness.run(E2E_SOURCE_URL=free_url(), SNOWFLAKE_ACCOUNT="")

    assert result.returncode == 2
    assert "SNOWFLAKE_ACCOUNT" in result.stderr
    assert harness.calls() == []


def test_a_prefix_that_is_not_a_ci_one_is_refused(harness):
    result = harness.run(E2E_SOURCE_URL=free_url(), E2E_RUN_ID="x; drop")
    assert result.returncode == 2
    assert harness.calls() == []


# --- the run, with an existing source allowed ---


def run_allowing_existing(harness, source, *args, **env):
    return harness.run(*args, E2E_SOURCE_URL=source.url, E2E_ALLOW_EXISTING="1", **env)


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


def test_the_api_key_is_sent_to_the_source(harness):
    with fake_source() as source:
        run_allowing_existing(harness, source, "--days", "1")
    assert source.keys and set(source.keys) == {"test-key"}


def test_every_make_target_runs_with_the_unique_prefixes(harness):
    with fake_source() as source:
        run_allowing_existing(harness, source, "--days", "1")

    raw = [line for line in harness.raw_calls() if line.startswith("make ")]
    assert raw
    assert all("prefix=ci4242_" in line and "groups=ci4242_" in line for line in raw)


def test_it_waits_for_the_stream_to_catch_up_before_reconciling(harness):
    with fake_source() as source:
        run_allowing_existing(harness, source, "--days", "1")

    calls = harness.calls()
    execs = [i for i, c in enumerate(calls) if c.startswith("docker") and "exec" in c]
    assert execs and max(execs) < calls.index("make reconcile")


def test_a_stream_that_never_catches_up_fails_the_run_after_the_timeout(harness):
    harness.metrics.write_text("retail_stream_caught_up 0.0\nretail_stream_enriched_total 1.0\n")
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "1", E2E_TIMEOUT_S="1", E2E_POLL_S="0.1")

    assert result.returncode != 0
    assert "make reconcile" not in harness.calls()
    assert "make stop" in harness.calls()  # and it still cleans up


def test_reconcile_failing_fails_the_run_with_its_code_and_still_cleans_up(harness):
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "1", E2E_STUB_FAIL="make reconcile")

    assert result.returncode != 0
    assert "make stop" in harness.calls()
    assert any(c.startswith("uv run") and "e2e_drop_schemas.py" in c for c in harness.calls())


def test_a_failing_deploy_stops_there_and_cleans_up(harness):
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "1", E2E_STUB_FAIL="make deploy")

    assert result.returncode != 0
    assert not any(c.startswith("make run-day") for c in harness.calls())
    assert "make stop" in harness.calls()


def test_cleanup_drops_only_the_ci_schemas_of_this_run(harness):
    with fake_source() as source:
        run_allowing_existing(harness, source, "--days", "1")

    [drop] = [line for line in harness.raw_calls() if "e2e_drop_schemas.py" in line]
    assert "prefix=ci4242_" in drop


def test_an_existing_source_is_neither_started_nor_taken_down(harness):
    with fake_source() as source:
        run_allowing_existing(harness, source, "--days", "1")

    calls = harness.calls()
    assert "make source" not in calls
    assert not any(c.startswith("docker compose") and "down" in c for c in calls)


def test_the_run_never_prints_a_secret_and_never_passes_it_as_an_argument(harness):
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "1")

    assert SECRET not in result.stdout + result.stderr
    assert SECRET not in harness.log.read_text()


def test_a_run_id_with_the_github_shape_gives_a_valid_prefix(harness):
    result = harness.run("--dry-run", E2E_SOURCE_URL=free_url(), E2E_RUN_ID="1234567890a2")
    prefix = re.search(r"SNOWFLAKE_SCHEMA_PREFIX=(\S+)", result.stdout)
    assert prefix and re.fullmatch(r"ci[0-9a-z]+_", prefix.group(1))


# --- a fresh kit, and the cleanup of a run that was cancelled ---


def test_a_fresh_kit_is_started_with_the_clock_at_the_first_dataset_day_and_taken_down_after(harness):
    result = harness.run(E2E_SOURCE_URL=free_url(), E2E_TIMEOUT_S="1", E2E_POLL_S="0.1")

    assert result.returncode != 0  # nothing ever answers on that port
    raw = harness.raw_calls()
    [source] = [line for line in raw if line.startswith("make source")]
    assert f"clock={day(0)}" in source
    assert "project=de-e2e-kit-4242" in source
    assert any(line.startswith("docker compose") and " down" in line.split(" | ")[0] for line in raw)
    assert "make deploy" not in harness.calls()  # it never got that far


def test_the_app_runs_in_its_own_compose_project_so_the_leads_containers_are_safe(harness):
    with fake_source() as source:
        run_allowing_existing(harness, source, "--days", "1")

    projects = {line.split("project=")[1] for line in harness.raw_calls() if line.startswith("make ")}
    assert projects == {"de-e2e-4242"}


def test_cleanup_mode_stops_the_app_and_drops_the_schemas_without_running_anything_else(harness):
    result = harness.run("--cleanup")

    assert result.returncode == 0, result.stderr
    calls = harness.calls()
    assert "make stop" in calls
    assert any("e2e_drop_schemas.py" in c for c in calls)
    assert not any(c.startswith(("make deploy", "make stream", "make source", "make run-day")) for c in calls)
    assert not any(c.startswith("docker compose") and " down" in c for c in calls)  # not the kit


def test_cleanup_mode_takes_the_kit_down_only_when_asked(harness):
    harness.run("--cleanup", "--with-kit")
    assert any(c.startswith("docker compose") and " down" in c for c in harness.calls())


def test_cleanup_mode_still_refuses_a_prefix_that_is_not_a_ci_one(harness):
    result = harness.run("--cleanup", E2E_RUN_ID="x; drop")
    assert result.returncode == 2
    assert harness.calls() == []


# --- a green reconcile that compared nothing is a failure ---


def test_a_report_with_settled_days_passes(harness):
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "9")
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_reconcile_that_exits_zero_but_checked_no_settled_day_fails_with_code_4(harness):
    # as_of is the day after the last loaded one; every day is newer than settled_until
    harness.report.write_text(reconcile_report(PERIOD[0] - timedelta(days=1), 3))
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "3")

    assert result.returncode == 4
    assert "proved nothing" in (result.stdout + result.stderr).lower()
    assert "make stop" in harness.calls()  # cleanup still runs


def test_a_report_that_checked_no_days_at_all_fails_with_code_4(harness):
    harness.report.write_text(reconcile_report(PERIOD[0] + timedelta(days=5), 0))
    with fake_source() as source:
        assert run_allowing_existing(harness, source, "--days", "3").returncode == 4


def test_a_report_the_script_cannot_read_fails_with_code_4(harness):
    harness.report.write_text("RESULT: OK\n")
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "3")
    assert result.returncode == 4
    assert "report" in (result.stdout + result.stderr).lower()


def test_settled_days_are_counted_from_the_start_of_the_dataset_not_from_a_fixed_date(harness):
    harness.report.write_text(reconcile_report(PERIOD[0], 3))  # exactly the first day is settled
    with fake_source() as source:
        assert run_allowing_existing(harness, source, "--days", "3").returncode == 0


def test_a_failing_reconcile_keeps_its_own_exit_code_rather_than_4(harness):
    harness.report.write_text(reconcile_report(PERIOD[0] - timedelta(days=1), 3))
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--days", "3", E2E_STUB_FAIL="make reconcile")
    assert result.returncode not in (0, 4)


# --- --smoke: a quick plumbing check that accepts having nothing settled ---


def test_a_smoke_run_with_nothing_settled_passes_but_says_it_proved_nothing(harness):
    harness.report.write_text(reconcile_report(PERIOD[0] - timedelta(days=1), 3))
    with fake_source() as source:
        result = run_allowing_existing(harness, source, "--smoke", "--days", "3")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "proved nothing" in (result.stdout + result.stderr).lower()


def test_smoke_does_not_hide_a_reconcile_that_fails(harness):
    with fake_source() as source:
        result = run_allowing_existing(
            harness, source, "--smoke", "--days", "3", E2E_STUB_FAIL="make reconcile"
        )
    assert result.returncode not in (0, 4)


def test_smoke_without_days_runs_the_short_default(harness):
    result = harness.run("--dry-run", "--smoke", E2E_SOURCE_URL=free_url())
    assert 0 < result.stdout.count("make run-day") < 9


def test_smoke_is_not_needed_for_a_run_long_enough_to_settle_days(harness):
    harness.report.write_text(reconcile_report(PERIOD[0] - timedelta(days=1), 9))
    with fake_source() as source:
        assert run_allowing_existing(harness, source, "--days", "9").returncode == 4
