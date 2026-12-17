"""The pure parts of the e2e: which days to run, what the dataset covers, what a prefix may look like."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from retail.application.reconcile import ReconcileReport, format_report
from retail.domain.reconcile import LineDiff
from retail.entrypoints.cli import build_parser
from tests.scripts.support import PERIOD, load_script

lib = load_script("e2e_lib")


def test_each_day_is_paired_with_the_clock_that_publishes_it():
    # The source publishes day D when its clock reaches D+1.
    assert lib.plan(date(2031, 2, 24), date(2031, 3, 20), 3) == [
        (date(2031, 2, 24), date(2031, 2, 25)),
        (date(2031, 2, 25), date(2031, 2, 26)),
        (date(2031, 2, 26), date(2031, 2, 27)),
    ]


def test_the_plan_crosses_month_and_leap_day_boundaries():
    days = lib.plan(date(2032, 2, 28), date(2032, 3, 10), 3)
    assert [d.isoformat() for d, _ in days] == ["2032-02-28", "2032-02-29", "2032-03-01"]
    assert days[-1][1] == date(2032, 3, 2)


def test_asking_for_more_days_than_the_dataset_has_runs_the_whole_dataset():
    assert len(lib.plan(date(2031, 3, 18), date(2031, 3, 20), 10)) == 3


def test_the_last_clock_may_pass_the_end_of_the_period():
    [(day, clock)] = lib.plan(date(2031, 3, 20), date(2031, 3, 20), 1)
    assert (day, clock) == (date(2031, 3, 20), date(2031, 3, 21))


@pytest.mark.parametrize("days", [0, -1])
def test_a_number_of_days_below_one_is_refused(days):
    with pytest.raises(ValueError, match="E2E_DAYS"):
        lib.plan(date(2031, 2, 24), date(2031, 3, 20), days)


def test_the_dataset_range_comes_from_the_manifest(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"period": {"start": "2031-02-24", "end": "2031-03-20"}, "x": 1}))
    assert lib.read_period(manifest) == PERIOD


def test_a_manifest_without_a_period_is_a_clear_error(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    with pytest.raises(ValueError, match="period"):
        lib.read_period(manifest)


def test_a_metric_is_read_from_the_text_exposition():
    text = (
        '# HELP x y\n# TYPE x gauge\nretail_stream_caught_up 1.0\nretail_stream_pending_lines{reason="A"} 3\n'
    )
    assert lib.metric_value(text, "retail_stream_caught_up") == 1.0
    assert lib.metric_value(text, "retail_stream_pending_lines", 'reason="A"') == 3.0
    assert lib.metric_value(text, "missing") is None


@pytest.mark.parametrize("prefix", ["ci1_", "ci123456789012_", "ci42a_"])
def test_a_ci_prefix_is_accepted(prefix):
    lib.check_prefix(prefix)


@pytest.mark.parametrize(
    "prefix", ["", "ops_", "ci", "ci_", "ci1", "CI1_", "ci1__", "ci1;drop_", "BRONZE", "ci1 _"]
)
def test_anything_that_could_touch_a_schema_that_is_not_a_ci_one_is_refused(prefix):
    with pytest.raises(ValueError, match="prefix"):
        lib.check_prefix(prefix)


def test_the_schemas_to_drop_are_the_three_layers_of_that_prefix_only():
    drop = load_script("e2e_drop_schemas")
    assert drop.schemas_to_drop("ci123_") == ["CI123_BRONZE", "CI123_SILVER", "CI123_GOLD"]
    for bad in ("", "ops_", "ci_"):
        with pytest.raises(ValueError, match="prefix"):
            drop.schemas_to_drop(bad)


STEP = "retail_stream_last_step_timestamp_seconds"


def stream_text(caught_up: float, step: float) -> str:
    return f"retail_stream_caught_up {caught_up}\n{STEP} {step}\n"


def test_the_stream_has_caught_up_when_a_sample_taken_after_the_clock_move_says_so():
    # The gauge is sampled every 5 s, so a cycle must finish a margin after the move to trust it.
    moved = 1_000.0
    assert lib.stream_caught_up(stream_text(1, moved + lib.CAUGHT_UP_MARGIN_S), moved)
    assert not lib.stream_caught_up(stream_text(1, moved + lib.CAUGHT_UP_MARGIN_S - 1), moved)


def test_a_stream_with_lag_has_not_caught_up_however_late_the_cycle():
    assert not lib.stream_caught_up(stream_text(0, 10_000), 1_000)


def test_a_stream_that_does_not_report_yet_has_not_caught_up():
    assert not lib.stream_caught_up("", 1_000)
    assert not lib.stream_caught_up("retail_stream_caught_up 1\n", 1_000)


def test_the_margin_covers_the_sampling_interval_of_the_stream():
    assert lib.CAUGHT_UP_MARGIN_S > 5


# --- how many days, and whether the reconcile proved anything ---


def test_the_settle_days_are_the_ones_reconcile_uses_by_default():
    assert lib.settle_days() == build_parser().parse_args(["reconcile"]).settle_days


def test_the_default_run_is_three_days_longer_than_the_settle_window():
    assert lib.default_days() == lib.settle_days() + 3


def test_the_default_run_leaves_at_least_two_settled_days():
    assert lib.expected_settled(lib.default_days(), lib.settle_days()) >= 2


@pytest.mark.parametrize(
    ("days", "settle", "settled"), [(9, 6, 4), (7, 6, 2), (6, 6, 1), (3, 6, 0), (1, 0, 1)]
)
def test_the_settled_days_a_run_will_have(days, settle, settled):
    # day i is settled when i <= days - settle: the clock stands on day `days` after the last one
    assert lib.expected_settled(days, settle) == settled


def empty_report(settled_until: date, checked: int) -> ReconcileReport:
    nothing = LineDiff((), (), ())
    return ReconcileReport(10, 8, 8, 8, 0, checked, settled_until, nothing, nothing, (), ())


def test_the_settled_days_are_read_from_the_real_report_format():
    start = PERIOD[0]
    text = format_report(empty_report(start + timedelta(days=3), 9))
    assert lib.settled_days(text, start) == 4


def test_settled_days_cannot_exceed_the_days_that_were_checked():
    start = PERIOD[0]
    assert lib.settled_days(format_report(empty_report(start + timedelta(days=30), 5)), start) == 5


def test_a_settled_until_before_the_dataset_means_no_settled_day():
    start = PERIOD[0]
    assert lib.settled_days(format_report(empty_report(start - timedelta(days=2), 9)), start) == 0


def test_a_report_in_another_shape_is_an_error_not_a_zero():
    with pytest.raises(ValueError, match="report"):
        lib.settled_days("RESULT: OK\n", PERIOD[0])


def test_a_report_with_tty_line_endings_is_still_read():
    start = PERIOD[0]
    text = format_report(empty_report(start + timedelta(days=3), 9)).replace("\n", "\r\n")
    assert lib.settled_days(text, start) == 4
