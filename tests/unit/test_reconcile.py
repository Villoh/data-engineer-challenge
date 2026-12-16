from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from retail.domain.models import Channel, LineType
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


def test_keys_present_on_one_side_only_are_listed_sorted():
    a, b, c = (make_enriched(ticket_id=t) for t in ("T-1", "T-2", "T-3"))
    diff = diff_lines(keyed(c, a), keyed(b))
    assert diff.only_in_view == ("T-1-1", "T-3-1")
    assert diff.only_in_topic == ("T-2-1",)
    assert not diff.is_empty


def test_a_field_mismatch_names_the_key_the_field_and_both_values():
    view, topic = make_enriched(region="IBERIA-NORTE"), make_enriched(region="IBERIA-ESTE")
    diff = diff_lines(keyed(view), keyed(topic))
    assert diff.mismatches == (FieldMismatch("T-1-1", "region", "IBERIA-NORTE", "IBERIA-ESTE"),)
    assert not diff.is_empty


def test_every_mismatching_field_of_a_line_is_reported_in_field_order():
    view = make_enriched(family="CAMISAS", quantity=1)
    topic = make_enriched(family="PUNTO", quantity=2)
    diff = diff_lines(keyed(view), keyed(topic))
    assert [m.field for m in diff.mismatches] == ["family", "quantity"]


@pytest.mark.parametrize(
    ("field", "view_value", "topic_value"),
    [
        ("line_no", 1, 2),
        ("line_type", LineType.SALE, LineType.RETURN),
        ("business_date", DAY, DAY + timedelta(days=1)),
        ("store_code", MAD, BCN),
        ("region", "A", "B"),
        ("sku", "S1", "S2"),
        ("family", "A", "B"),
        ("list_price_eur", Decimal("20.00"), Decimal("21.00")),
        ("channel", Channel.STORE, Channel.ONLINE),
        ("quantity", 1, 2),
        ("net_amount_local", Decimal("10.00"), Decimal("11.00")),
        ("currency", "EUR", "GBP"),
        ("net_amount_eur", Decimal("10.00"), Decimal("11.00")),
    ],
)
def test_every_field_of_the_enriched_line_is_compared(field, view_value, topic_value):
    view, topic = make_enriched(**{field: view_value}), make_enriched(**{field: topic_value})
    # Same key on both sides, so a differing line_no is a field mismatch and not a different line.
    diff = diff_lines({"K": view}, {"K": topic})
    assert diff.mismatches == (FieldMismatch("K", field, view_value, topic_value),)


@pytest.mark.parametrize("field", ["net_amount_local", "net_amount_eur", "list_price_eur"])
@pytest.mark.parametrize(
    ("view_value", "topic_value", "equal"),
    [
        ("10.0", "10.00", True),
        ("10.004", "10.00", True),
        ("10.005", "10.01", True),  # rounds half up
        ("10.00", "10.01", False),
        ("10.014", "10.016", False),
    ],
)
def test_amounts_are_compared_exactly_after_rounding_to_cents(field, view_value, topic_value, equal):
    view = make_enriched(**{field: Decimal(view_value)})
    topic = make_enriched(**{field: Decimal(topic_value)})
    assert diff_lines(keyed(view), keyed(topic)).is_empty is equal


def test_the_event_timestamp_is_ignored_because_the_view_does_not_have_it():
    view = make_enriched(event_ts=datetime(2000, 1, 1, tzinfo=UTC))
    topic = make_enriched(event_ts=datetime(2026, 10, 1, 12, tzinfo=UTC))
    assert diff_lines(keyed(view), keyed(topic)).is_empty


def test_mismatches_are_ordered_by_key():
    view = keyed(make_enriched(ticket_id="T-2", region="A"), make_enriched(ticket_id="T-1", region="A"))
    topic = keyed(make_enriched(ticket_id="T-2", region="B"), make_enriched(ticket_id="T-1", region="B"))
    assert [m.key for m in diff_lines(view, topic).mismatches] == ["T-1-1", "T-2-1"]


# --- control_totals_from_lines ---


def test_no_lines_give_no_totals():
    assert control_totals_from_lines([]) == {}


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


def test_tickets_count_distinct_ticket_ids_with_at_least_one_sale_line():
    lines = [
        make_enriched(ticket_id="T-1", line_no=1),
        make_enriched(ticket_id="T-1", line_no=2),
        make_enriched(ticket_id="R-1", line_type=LineType.RETURN),
    ]
    assert control_totals_from_lines(lines)[(MAD, DAY)].tickets == 1


def test_a_day_with_only_returns_has_no_tickets_and_no_sales():
    totals = control_totals_from_lines(
        [make_enriched(line_type=LineType.RETURN, quantity=2, net_amount_local=Decimal("9.00"))]
    )
    assert totals[(MAD, DAY)] == Totals(0, 0, Decimal("0"), 2, Decimal("9.00"))


def test_stores_and_days_are_kept_apart():
    next_day = DAY + timedelta(days=1)
    lines = [
        make_enriched(ticket_id="T-1"),
        make_enriched(ticket_id="T-2", store_code=BCN),
        make_enriched(ticket_id="T-3", business_date=next_day),
    ]
    assert set(control_totals_from_lines(lines)) == {(MAD, DAY), (BCN, DAY), (MAD, next_day)}


def test_the_totals_are_in_local_currency():
    lines = [
        make_enriched(currency="MXN", net_amount_local=Decimal("1000.00"), net_amount_eur=Decimal("50.00"))
    ]
    assert control_totals_from_lines(lines)[(MAD, DAY)].sales_net_local == Decimal("1000.00")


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
        ("sales_units", 5, 3, 2),
        ("sales_net_local", Decimal("48.50"), Decimal("50.00"), Decimal("-1.50")),
        ("returns_units", 0, 1, -1),
        ("returns_net_local", Decimal("12.25"), Decimal("10.00"), Decimal("2.25")),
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


def test_a_row_only_in_the_actual_totals_is_a_discrepancy():
    assert diff_control_totals([], {(BCN, DAY): MATCHING}) == [
        Discrepancy(BCN, DAY, "missing_in_expected", None, None, None)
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
        {"sales_units": 1},
        {"sales_net": Decimal("0.01")},
        {"returns_units": 1},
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


def test_an_idle_row_present_on_both_sides_is_still_compared_with_the_busy_one():
    assert diff_control_totals([make_total()], {(MAD, DAY): IDLE})[0].field == "tickets"


def test_discrepancies_are_ordered_by_store_day_and_field():
    expected = [make_total(store_code=BCN, tickets=9), make_total(store_code=MAD, tickets=9)]
    actual = {(MAD, DAY): Totals(0, 0, Decimal("0"), 0, Decimal("0")), (BCN, DAY): MATCHING}
    found = [(d.store_code, d.field) for d in diff_control_totals(expected, actual)]
    assert found == [
        (BCN, "tickets"),
        (MAD, "tickets"),
        (MAD, "sales_units"),
        (MAD, "sales_net_local"),
        (MAD, "returns_units"),
        (MAD, "returns_net_local"),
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


def test_a_clean_line_diff_says_so():
    assert "no difference" in format_line_diff(LineDiff((), (), ())).lower()


def test_the_line_report_gives_counts_per_kind_and_only_the_first_examples():
    text = format_line_diff(mismatch_diff(n_view=5, n_topic=1, n_fields=4), limit=2)
    assert "only in view: 5" in text
    assert "only in topic: 1" in text
    assert "field mismatches: 4" in text
    assert "family: 2" in text and "region: 2" in text
    assert "V-0-1" in text and "V-1-1" in text
    assert "V-2-1" not in text
    assert "3 more" in text
    assert "P-0-1" in text
    assert "M-0-1" in text and "M-1-1" in text and "M-2-1" not in text


def test_a_mismatch_example_shows_both_values():
    diff = LineDiff((), (), (FieldMismatch("T-1-1", "region", "IBERIA-NORTE", "IBERIA-ESTE"),))
    text = format_line_diff(diff)
    assert "T-1-1" in text and "region" in text and "IBERIA-NORTE" in text and "IBERIA-ESTE" in text


def test_a_clean_discrepancy_list_says_so():
    assert "no discrepanc" in format_discrepancies([]).lower()


def test_the_discrepancy_report_gives_counts_per_field_and_only_the_first_examples():
    found = [
        Discrepancy(MAD, DAY, "tickets", 2, 1, -1),
        Discrepancy(BCN, DAY, "tickets", 3, 1, -2),
        Discrepancy(
            "ES-VGO-001", DAY, "sales_net_local", Decimal("10.00"), Decimal("12.50"), Decimal("2.50")
        ),
        Discrepancy("ES-ALC-001", DAY, "missing_in_actual", None, None, None),
    ]
    text = format_discrepancies(found, limit=2)
    assert "4 discrepancies" in text
    assert "tickets: 2" in text and "sales_net_local: 1" in text and "missing_in_actual: 1" in text
    assert MAD in text and BCN in text and "2026-10-01" in text
    assert "ES-VGO-001" not in text
    assert "2 more" in text


def test_a_discrepancy_example_shows_expected_actual_and_difference():
    found = [Discrepancy(MAD, DAY, "sales_net_local", Decimal("10.00"), Decimal("12.50"), Decimal("2.50"))]
    text = format_discrepancies(found)
    assert "10.00" in text and "12.50" in text and "2.50" in text
