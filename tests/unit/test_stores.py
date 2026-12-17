from datetime import date

import pytest

from retail.domain.calendar import business_date
from retail.domain.models import StoreVersion
from retail.domain.stores import build_store_timeline, store_at, store_for_sale
from retail.domain.tickets import parse_ticket
from tests.unit.fixtures import make_store, store_snapshots, store_timezone, ticket_message

D1, D2, D3, D4 = date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 3), date(2026, 10, 4)
MAD = make_store(store_code="ES-MAD-001")
BCN = make_store(store_code="ES-BCN-001", city="BCN")


# --- building the timeline from snapshots ---


def test_a_region_change_closes_the_old_version_the_day_the_new_one_starts():
    moved = make_store(region="IBERIA-ESTE")
    timeline = build_store_timeline({D1: [MAD], D2: [MAD], D3: [moved], D4: [moved]})
    assert timeline["ES-MAD-001"] == (StoreVersion(MAD, D1, D3), StoreVersion(moved, D3, None))


@pytest.mark.parametrize(
    "change",
    [
        {"name": "Madrid Centro"},
        {"currency": "GBP"},
    ],
)
def test_a_change_in_any_attribute_starts_a_new_version(change):
    changed = make_store(**change)
    timeline = build_store_timeline({D1: [MAD], D2: [changed]})
    assert timeline["ES-MAD-001"] == (StoreVersion(MAD, D1, D2), StoreVersion(changed, D2, None))


def test_a_store_that_disappears_is_closed_on_the_first_snapshot_without_it():
    timeline = build_store_timeline({D1: [MAD, BCN], D2: [MAD, BCN], D3: [MAD]})
    assert timeline["ES-BCN-001"] == (StoreVersion(BCN, D1, D3),)
    assert timeline["ES-MAD-001"] == (StoreVersion(MAD, D1, None),)


# --- looking a store up at a day ---


def test_store_at_returns_the_version_in_force_with_valid_to_exclusive():
    moved = make_store(region="IBERIA-ESTE")
    timeline = build_store_timeline({D1: [MAD], D3: [moved]})
    assert store_at(timeline, "ES-MAD-001", D1).record == MAD
    assert store_at(timeline, "ES-MAD-001", D2).record == MAD
    assert store_at(timeline, "ES-MAD-001", D3).record == moved
    assert store_at(timeline, "ES-MAD-001", date(2027, 1, 1)).record == moved


def test_store_at_is_none_once_the_store_has_disappeared():
    timeline = build_store_timeline({D1: [MAD], D2: []})
    assert store_at(timeline, "ES-MAD-001", D1).record == MAD
    assert store_at(timeline, "ES-MAD-001", D2) is None


# --- lookup for a sale: a sale is never lost because the snapshots saw the store late or dropped it ---


def test_a_sale_before_the_first_snapshot_gets_the_first_version():
    timeline = build_store_timeline({D2: [MAD], D4: [make_store(region="IBERIA-ESTE")]})
    assert store_at(timeline, "ES-MAD-001", D1) is None
    assert store_for_sale(timeline, "ES-MAD-001", D1).record == MAD


def test_a_sale_after_the_store_disappeared_gets_the_last_known_version():
    timeline = build_store_timeline({D1: [MAD], D2: [], D3: []})
    assert store_at(timeline, "ES-MAD-001", D3) is None
    assert store_for_sale(timeline, "ES-MAD-001", D3) == store_at(timeline, "ES-MAD-001", D1)


# --- fixtures ---


@pytest.mark.parametrize(
    ("case", "region"),
    [("region_change_before", "IBERIA-NORTE"), ("region_change_after", "IBERIA-ESTE")],
)
def test_a_sale_gets_the_region_in_force_on_its_business_date(case, region):
    (line, *_) = parse_ticket(ticket_message(case))
    day = business_date(line.event_ts, store_timezone(line.store_code))
    version = store_at(build_store_timeline(store_snapshots()), line.store_code, day)
    assert version.record.region == region
