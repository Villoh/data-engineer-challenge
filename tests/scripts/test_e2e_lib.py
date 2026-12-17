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
    # The source publishes day D when its clock reaches D+1: across a leap day, and past the period end.
    assert lib.plan(date(2032, 2, 28), date(2032, 3, 10), 3) == [
        (date(2032, 2, 28), date(2032, 2, 29)),
        (date(2032, 2, 29), date(2032, 3, 1)),
        (date(2032, 3, 1), date(2032, 3, 2)),
    ]
    assert lib.plan(date(2031, 3, 20), date(2031, 3, 20), 1) == [(date(2031, 3, 20), date(2031, 3, 21))]
    assert len(lib.plan(date(2031, 3, 18), date(2031, 3, 20), 10)) == 3  # capped to the dataset


def test_a_number_of_days_below_one_is_refused():
    with pytest.raises(ValueError, match="E2E_DAYS"):
        lib.plan(date(2031, 2, 24), date(2031, 3, 20), 0)


def test_the_dataset_range_comes_from_the_manifest(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"period": {"start": "2031-02-24", "end": "2031-03-20"}}))
    assert lib.read_period(manifest) == PERIOD
    manifest.write_text("{}")
    with pytest.raises(ValueError, match="period"):
        lib.read_period(manifest)


def test_a_metric_is_read_from_the_text_exposition():
    text = '# TYPE x gauge\nretail_stream_caught_up 1.0\nretail_stream_pending_lines{reason="A"} 3\n'
    assert lib.metric_value(text, "retail_stream_caught_up") == 1.0
    assert lib.metric_value(text, "retail_stream_pending_lines", 'reason="A"') == 3.0
    assert lib.metric_value(text, "missing") is None


def test_only_a_ci_prefix_may_name_schemas_to_drop():
    lib.check_prefix("ci42a_")
    for bad in ("", "ops_", "ci_", "ci1", "CI1_", "BRONZE", "ci1;drop_"):
        with pytest.raises(ValueError, match="prefix"):
            lib.check_prefix(bad)
    drop = load_script("e2e_drop_schemas")
    assert drop.schemas_to_drop("ci123_") == ["CI123_BRONZE", "CI123_SILVER", "CI123_GOLD"]


def test_the_stream_has_caught_up_only_when_a_sample_after_the_clock_move_says_so():
    moved = 1_000.0

    def text(caught_up: float, step: float) -> str:
        return f"retail_stream_caught_up {caught_up}\nretail_stream_last_step_timestamp_seconds {step}\n"

    assert lib.stream_caught_up(text(1, moved + lib.CAUGHT_UP_MARGIN_S), moved)
    assert not lib.stream_caught_up(text(1, moved + lib.CAUGHT_UP_MARGIN_S - 1), moved)  # sample too old
    assert not lib.stream_caught_up(text(0, 10_000), moved)  # lag
    assert not lib.stream_caught_up("", moved)  # not reporting yet


def test_the_default_run_leaves_settled_days_to_compare():
    assert lib.settle_days() == build_parser().parse_args(["reconcile"]).settle_days
    assert lib.expected_settled(lib.default_days(), lib.settle_days()) >= 2
    # day i is settled when i <= days - settle: the clock stands on day `days` after the last one
    assert [lib.expected_settled(d, 6) for d in (9, 6, 3)] == [4, 1, 0]


def empty_report(settled_until: date, checked: int) -> ReconcileReport:
    nothing = LineDiff((), (), ())
    return ReconcileReport(10, 8, 8, 8, 0, checked, settled_until, nothing, nothing, (), ())


def test_the_settled_days_are_read_from_the_real_report_format():
    start = PERIOD[0]
    text = format_report(empty_report(start + timedelta(days=3), 9))
    assert lib.settled_days(text, start) == 4
    assert lib.settled_days(text.replace("\n", "\r\n"), start) == 4  # tty line endings
    assert lib.settled_days(format_report(empty_report(start + timedelta(days=30), 5)), start) == 5
    assert lib.settled_days(format_report(empty_report(start - timedelta(days=2), 9)), start) == 0
    with pytest.raises(ValueError, match="report"):
        lib.settled_days("RESULT: OK\n", start)
