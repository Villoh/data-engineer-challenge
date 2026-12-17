from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from retail.domain.models import LineType
from retail.domain.reconcile import (
    Discrepancy,
    FieldMismatch,
    LineDiff,
    Totals,
    control_totals_from_lines,
    diff_control_totals,
    diff_lines,
    format_discrepancies,
    format_line_diff,
)
from tests.unit.fixtures import make_enriched, make_total

DAY = date(2026, 10, 1)
MAD, BCN = "ES-MAD-001", "ES-BCN-001"


def keyed(*lines):
    return {line.key: line for line in lines}


# --- diff_lines ---


def test_identical_views_have_no_difference():
    line = make_enriched()
    diff = diff_lines(keyed(line), keyed(line))
    assert diff == LineDiff(only_in_view=(), only_in_topic=(), mismatches=())
    assert diff.is_empty


def test_a_field_mismatch_names_the_key_the_field_and_both_values():
    view, topic = make_enriched(region="IBERIA-NORTE"), make_enriched(region="IBERIA-ESTE")
    diff = diff_lines(keyed(view), keyed(topic))
    assert diff.mismatches == (FieldMismatch("T-1-1", "region", "IBERIA-NORTE", "IBERIA-ESTE"),)
    assert not diff.is_empty


@pytest.mark.parametrize(
    ("field", "view_value", "topic_value"),
    [
        ("line_type", LineType.SALE, LineType.RETURN),
        ("region", "A", "B"),
        ("family", "A", "B"),
        ("list_price_eur", Decimal("20.00"), Decimal("21.00")),
        ("net_amount_eur", Decimal("10.00"), Decimal("11.00")),
    ],
)
def test_every_field_of_the_enriched_line_is_compared(field, view_value, topic_value):
    view, topic = make_enriched(**{field: view_value}), make_enriched(**{field: topic_value})
    # Same key on both sides, so a differing line_no is a field mismatch and not a different line.
    diff = diff_lines({"K": view}, {"K": topic})
    assert diff.mismatches == (FieldMismatch("K", field, view_value, topic_value),)


@pytest.mark.parametrize(
    ("view_value", "topic_value", "equal"),
    [("10.0", "10.00", True), ("10.005", "10.01", True), ("10.00", "10.01", False)],  # half up
)
def test_amounts_are_compared_exactly_after_rounding_to_cents(view_value, topic_value, equal):
    view = make_enriched(net_amount_eur=Decimal(view_value))
    topic = make_enriched(net_amount_eur=Decimal(topic_value))
    assert diff_lines(keyed(view), keyed(topic)).is_empty is equal


# --- control_totals_from_lines ---


def test_sales_and_returns_are_summed_per_store_and_business_date():
    lines = [
        make_enriched(ticket_id="T-1", line_no=1, quantity=2, net_amount_local=Decimal("20.10")),
        make_enriched(ticket_id="T-1", line_no=2, quantity=1, net_amount_local=Decimal("5.05")),
        make_enriched(ticket_id="T-2", quantity=3, net_amount_local=Decimal("30.00")),
        make_enriched(
            ticket_id="R-1", line_type=LineType.RETURN, quantity=1, net_amount_local=Decimal("8.00")
        ),
    ]
    assert control_totals_from_lines(lines) == {
        (MAD, DAY): Totals(
            tickets=2,
            sales_units=6,
            sales_net_local=Decimal("55.15"),
            returns_units=1,
            returns_net_local=Decimal("8.00"),
        )
    }


# --- diff_control_totals ---

MATCHING = Totals(
    tickets=2,
    sales_units=3,
    sales_net_local=Decimal("50.00"),
    returns_units=1,
    returns_net_local=Decimal("10.00"),
)


def test_matching_totals_have_no_discrepancy():
    assert diff_control_totals([make_total()], {(MAD, DAY): MATCHING}) == []


def test_amounts_within_a_cent_are_tolerated_and_beyond_it_are_not():
    within = Totals(2, 3, Decimal("50.01"), 1, Decimal("9.99"))
    assert diff_control_totals([make_total()], {(MAD, DAY): within}) == []
    beyond = Totals(2, 3, Decimal("50.02"), 1, Decimal("10.00"))
    (found,) = diff_control_totals([make_total()], {(MAD, DAY): beyond})
    assert found.field == "sales_net_local"


@pytest.mark.parametrize(
    ("field", "actual_value", "expected_value", "difference"),
    [
        ("tickets", 1, 2, -1),
        ("sales_net_local", Decimal("48.50"), Decimal("50.00"), Decimal("-1.50")),
        ("returns_units", 0, 1, -1),
    ],
)
def test_each_total_is_compared_and_the_difference_is_actual_minus_expected(
    field, actual_value, expected_value, difference
):
    totals = replace(MATCHING, **{field: actual_value})
    assert diff_control_totals([make_total()], {(MAD, DAY): totals}) == [
        Discrepancy(MAD, DAY, field, expected_value, actual_value, difference)
    ]


def test_a_row_only_in_the_expected_totals_is_a_discrepancy():
    assert diff_control_totals([make_total()], {}) == [
        Discrepancy(MAD, DAY, "missing_in_actual", None, None, None)
    ]


IDLE = Totals(0, 0, Decimal("0.00"), 0, Decimal("0.00"))


def test_an_idle_day_listed_by_only_one_side_is_not_a_discrepancy():
    idle = make_total(
        tickets=0, sales_units=0, sales_net=Decimal("0.00"), returns_units=0, returns_net=Decimal("0")
    )
    assert diff_control_totals([idle], {}) == []
    assert diff_control_totals([], {(MAD, DAY): IDLE}) == []


@pytest.mark.parametrize(
    "number",
    [
        {"tickets": 1},
        {"returns_net": Decimal("0.01")},
    ],
)
def test_a_one_sided_row_with_any_non_zero_number_is_a_discrepancy(number):
    idle = {
        "tickets": 0,
        "sales_units": 0,
        "sales_net": Decimal("0"),
        "returns_units": 0,
        "returns_net": Decimal("0"),
    }
    expected = make_total(**{**idle, **number})
    assert diff_control_totals([expected], {}) == [
        Discrepancy(MAD, DAY, "missing_in_actual", None, None, None)
    ]
    actual = Totals(
        tickets=number.get("tickets", 0),
        sales_units=number.get("sales_units", 0),
        sales_net_local=number.get("sales_net", Decimal("0")),
        returns_units=number.get("returns_units", 0),
        returns_net_local=number.get("returns_net", Decimal("0")),
    )
    assert diff_control_totals([], {(MAD, DAY): actual}) == [
        Discrepancy(MAD, DAY, "missing_in_expected", None, None, None)
    ]


# --- reports ---


def mismatch_diff(n_view: int, n_topic: int, n_fields: int) -> LineDiff:
    return LineDiff(
        only_in_view=tuple(f"V-{i}-1" for i in range(n_view)),
        only_in_topic=tuple(f"P-{i}-1" for i in range(n_topic)),
        mismatches=tuple(
            FieldMismatch(f"M-{i}-1", "region" if i % 2 else "family", "a", "b") for i in range(n_fields)
        ),
    )


# --- reports ---


def test_the_line_report_counts_every_kind_and_lists_only_the_first_examples():
    diff = LineDiff(
        only_in_view=("V-1", "V-2", "V-3"),
        only_in_topic=("P-1",),
        mismatches=(FieldMismatch("M-1", "region", "NORTE", "ESTE"),),
    )
    text = format_line_diff(diff, limit=2)
    assert "only in view: 3" in text and "only in topic: 1" in text and "field mismatches: 1" in text
    assert "V-2" in text and "V-3" not in text and "1 more" in text
    assert "NORTE" in text and "ESTE" in text
    assert "no difference" in format_line_diff(LineDiff((), (), ())).lower()


def test_the_discrepancy_report_counts_per_field_and_shows_expected_actual_and_difference():
    found = [
        Discrepancy(MAD, DAY, "sales_net_local", Decimal("10.00"), Decimal("12.50"), Decimal("2.50")),
        Discrepancy(BCN, DAY, "missing_in_actual", None, None, None),
    ]
    text = format_discrepancies(found, limit=1)
    assert "2 discrepancies" in text and "sales_net_local: 1" in text and "missing_in_actual: 1" in text
    assert "10.00" in text and "12.50" in text and "2.50" in text and "1 more" in text
    assert "no discrepanc" in format_discrepancies([]).lower()
