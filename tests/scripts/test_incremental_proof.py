"""The pure parts of scripts/incremental_proof.py. The proof itself needs Snowflake and is run by hand."""

from __future__ import annotations

import pytest

from tests.scripts.support import load_script

proof = load_script("incremental_proof")


def test_the_cuts_follow_the_timeline_and_end_with_the_last_loads_before_the_final_one():
    timeline = list(range(100))
    cuts = proof.pick_cuts(timeline, fractions=(0.5, 0.7), tail=3)
    assert cuts == [50, 70, 96, 97, 98]  # the final load (99) is the last batch


def test_cuts_never_repeat_or_go_backwards():
    timeline = list(range(10))
    cuts = proof.pick_cuts(timeline, fractions=(0.5, 0.5, 0.6), tail=2)
    assert cuts == sorted(set(cuts))


def test_a_timeline_that_is_too_short_to_cut_is_refused():
    with pytest.raises(ValueError, match="distinct load times"):
        proof.pick_cuts([1, 2, 3])


def test_every_cut_opens_a_batch_and_the_last_one_takes_everything_left():
    assert proof.batches([10, 20, 30]) == [(10, 20), (20, 30), (30, None)]


def test_the_comparison_checks_counts_both_differences_and_a_hash_on_the_given_columns():
    sql = proof.comparison_sql("A.T", "B.T", ["x", "y"])
    assert (
        sql["left_minus_right"] == "select count(*) from (select x, y from A.T except select x, y from B.T)"
    )
    assert (
        sql["right_minus_left"] == "select count(*) from (select x, y from B.T except select x, y from A.T)"
    )
    assert sql["hash_left"] == "select hash_agg(x, y) from A.T"
    assert sql["rows_left"] == "select count(*) from A.T" and sql["rows_right"] == "select count(*) from B.T"


def test_bookkeeping_columns_are_the_underscored_ones():
    assert proof.is_bookkeeping("_deleted") and proof.is_bookkeeping("_loaded_at")
    assert not proof.is_bookkeeping("net_amount_eur")


def test_the_median_of_three_ignores_one_slow_run():
    assert proof.median_seconds([8.0, 30.0, 9.0]) == 9.0


@pytest.mark.parametrize("prefix", ["", "BRONZE", "SILVER", "GOLD", "ops", "OPS", "1OPS_"])
def test_it_refuses_a_prefix_that_could_touch_the_real_schemas(prefix, capsys):
    assert proof.main(["--prefix", prefix]) == 2
