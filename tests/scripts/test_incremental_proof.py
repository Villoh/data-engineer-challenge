"""The pure parts of scripts/incremental_proof.py. The proof itself needs Snowflake and is run by hand."""

from __future__ import annotations

import pytest

from tests.scripts.support import load_script

proof = load_script("incremental_proof")


def test_the_cuts_and_batches_follow_the_timeline_and_a_real_schema_prefix_is_refused():
    cuts = proof.pick_cuts(list(range(100)), fractions=(0.5, 0.7), tail=3)
    assert cuts == [50, 70, 96, 97, 98]  # the final load (99) is the last batch
    assert proof.batches([10, 20, 30]) == [(10, 20), (20, 30), (30, None)]
    with pytest.raises(ValueError, match="distinct load times"):
        proof.pick_cuts([1, 2, 3])
    for prefix in ("", "GOLD"):  # a prefix that could touch the real schemas
        assert proof.main(["--prefix", prefix]) == 2
