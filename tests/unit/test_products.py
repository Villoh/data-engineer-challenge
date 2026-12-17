import itertools
import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from retail.domain.models import ProductChange, ProductVersion, Rejection, RejectReason
from retail.domain.products import ProductTimeline, parse_catalog_change
from retail.domain.tickets import parse_ticket
from tests.unit.fixtures import catalog_messages, make_attrs, make_change, ticket_message

SKU = "111111-800-M"


def at(hour: int, minute: int = 0, day: int = 1) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def timeline_of(*changes: ProductChange) -> ProductTimeline:
    timeline = ProductTimeline()
    for change in changes:
        timeline.apply(change)
    return timeline


def parsed(raw: str) -> ProductChange:
    result = parse_catalog_change(raw)
    assert isinstance(result, ProductChange), result
    return result


def fixture_timeline() -> ProductTimeline:
    return timeline_of(*(parsed(raw) for raw in catalog_messages()))


def catalog_json(**top: object) -> str:
    base = {"seq": 1, "op": "I", "changed_at": "2026-08-01T00:56:42Z", "sku": SKU, "after": None}
    after = {
        "sku": SKU,
        "model_code": "111111",
        "model_name": "CAMISA",
        "family": "CAMISAS",
        "section": "MUJER",
        "color_code": "800",
        "color_name": "NEGRO",
        "size": "M",
        "season": "OI",
        "list_price_eur": "49.95",
        "status": "ACTIVE",
    }
    return json.dumps({**base, "after": after, **top})


# --- parse_catalog_change ---


def test_an_insert_is_parsed_with_its_attributes_and_a_decimal_price():
    change = parsed(catalog_messages()[0])
    assert (change.seq, change.op, change.sku) == (7, "I", "295872-800-M")
    assert change.changed_at == datetime(2026, 8, 1, 0, 56, 42, tzinfo=UTC)
    assert change.after == make_attrs(
        sku="295872-800-M",
        model_code="295872",
        model_name="VESTIDO SATINADA",
        family="VESTIDOS",
        section="KIDS",
        color_code="800",
        color_name="NEGRO",
        size="M",
        season="OI",
        list_price_eur=Decimal("49.95"),
        status="ACTIVE",
    )


def test_truncated_json_is_rejected_as_malformed():
    rejection = parse_catalog_change(catalog_json()[:40])
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.MALFORMED_JSON


@pytest.mark.parametrize("field", ["seq", "sku"])
def test_a_change_without_a_required_field_is_rejected_naming_it(field):
    payload = json.loads(catalog_json())
    del payload[field]
    rejection = parse_catalog_change(json.dumps(payload))
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.MISSING_FIELD
    assert field in rejection.detail


@pytest.mark.parametrize(
    "raw",
    [
        catalog_json(op="X"),
        catalog_json(changed_at="soon"),
        catalog_json(changed_at="2026-08-01T00:56:42"),  # no offset
        catalog_json(after={**json.loads(catalog_json())["after"], "list_price_eur": "cheap"}),
        "[]",
    ],
)
def test_an_unparseable_change_is_rejected_as_invalid(raw):
    rejection = parse_catalog_change(raw)
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.INVALID_VALUE


# --- the timeline of one SKU ---


def test_a_version_is_valid_from_its_change_inclusive_to_the_next_one_exclusive():
    timeline = timeline_of(
        make_change(1, "I", at(9), list_price_eur=Decimal("20.00")),
        make_change(2, "U", at(11), list_price_eur=Decimal("15.00")),
    )
    first = timeline.product_at(SKU, at(9))
    assert first == ProductVersion(make_attrs(list_price_eur=Decimal("20.00")), at(9), at(11))
    assert timeline.product_at(SKU, at(10, 59)) == first
    second = timeline.product_at(SKU, at(11))
    assert second == ProductVersion(make_attrs(list_price_eur=Decimal("15.00")), at(11), None)
    assert timeline.product_at(SKU, at(23)) == second


def test_a_delete_closes_the_current_version_but_the_history_stays_queryable():
    timeline = timeline_of(make_change(1, "I", at(9)), make_change(2, "D", at(11)))
    before = timeline.product_at(SKU, at(10))
    assert before == ProductVersion(make_attrs(), at(9), at(11))
    assert timeline.product_at(SKU, at(11)) is None
    assert timeline.product_at(SKU, at(23)) is None


# --- incremental use: changes arrive one by one, possibly out of order ---


def test_the_order_of_application_does_not_change_the_answer():
    changes = [
        make_change(1, "I", at(9), list_price_eur=Decimal("20.00")),
        make_change(2, "U", at(11), list_price_eur=Decimal("15.00")),
        make_change(3, "U", at(13), list_price_eur=Decimal("10.00")),
        make_change(4, "D", at(15)),
    ]
    instants = [at(h, m) for h in range(8, 17) for m in (0, 30)]
    expected = [timeline_of(*changes).product_at(SKU, t) for t in instants]
    for order in itertools.permutations(changes):
        assert [timeline_of(*order).product_at(SKU, t) for t in instants] == expected


def test_a_late_change_in_the_past_splits_the_version_that_was_current():
    timeline = timeline_of(make_change(1, "I", at(9), family="A"), make_change(3, "U", at(13), family="C"))
    assert timeline.product_at(SKU, at(12)).attrs.family == "A"
    timeline.apply(make_change(2, "U", at(11), family="B"))
    assert timeline.product_at(SKU, at(12)) == ProductVersion(make_attrs(family="B"), at(11), at(13))
    assert timeline.product_at(SKU, at(10)) == ProductVersion(make_attrs(family="A"), at(9), at(11))


def test_applying_the_same_change_twice_is_the_same_as_once():
    change = make_change(1, "I", at(9))
    timeline = timeline_of(change, change)
    assert timeline.product_at(SKU, at(12)) == ProductVersion(make_attrs(), at(9), None)


# --- the fixture cases ---


@pytest.mark.parametrize(
    ("case", "sku", "price"),
    [
        ("price_change_before", "295872-800-M", Decimal("49.95")),
        ("price_change_after", "295872-800-M", Decimal("34.95")),
    ],
)
def test_a_sale_gets_the_list_price_in_force_at_its_instant(case, sku, price):
    line = next(line for line in parse_ticket(ticket_message(case)) if line.sku == sku)
    assert fixture_timeline().product_at(sku, line.event_ts).attrs.list_price_eur == price


@pytest.mark.parametrize(
    ("case", "family"),
    [("family_change_before", "CAMISAS"), ("family_change_after", "SOBRECAMISAS")],
)
def test_a_sale_gets_the_family_in_force_at_its_instant(case, family):
    sku = "774654-250-XS"
    line = next(line for line in parse_ticket(ticket_message(case)) if line.sku == sku)
    assert fixture_timeline().product_at(sku, line.event_ts).attrs.family == family


# --- lookup for a sale: a sale is never lost because the catalog knew the SKU late or dropped it ---


def test_a_sale_before_the_first_version_gets_the_first_version():
    timeline = timeline_of(
        make_change(1, "I", at(9), family="FIRST"), make_change(2, "U", at(11), family="SECOND")
    )
    assert timeline.product_at(SKU, at(8)) is None
    assert timeline.product_for_sale(SKU, at(8)) == timeline.product_at(SKU, at(9))
    assert timeline.product_for_sale(SKU, at(8)).attrs.family == "FIRST"


def test_a_sale_after_a_delete_gets_the_last_known_version():
    timeline = timeline_of(make_change(1, "I", at(9), family="LAST"), make_change(2, "D", at(11)))
    assert timeline.product_at(SKU, at(12)) is None
    assert timeline.product_for_sale(SKU, at(12)) == timeline.product_at(SKU, at(10))


def test_a_sale_of_a_sku_without_history_has_no_version():
    assert ProductTimeline().product_for_sale(SKU, at(12)) is None
    assert timeline_of(make_change(1, "I", at(9))).product_for_sale("OTHER-SKU", at(12)) is None


def test_a_sale_that_arrives_before_the_catalog_insert_is_kept_with_the_first_attributes():
    (line, *_) = parse_ticket(ticket_message("sale_before_catalog_insert"))
    timeline = fixture_timeline()
    assert timeline.product_at(line.sku, line.event_ts) is None
    version = timeline.product_for_sale(line.sku, line.event_ts)
    assert version.attrs.family == "VESTIDOS"
    assert version.attrs.list_price_eur == Decimal("43.95")
    assert line.event_ts < version.valid_from
