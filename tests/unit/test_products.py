import itertools
import json
import random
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


def test_a_delete_has_no_attributes():
    change = parsed(catalog_json(op="D", after=None))
    assert (change.op, change.after) == ("D", None)


def test_the_price_is_read_from_its_text_whether_it_comes_as_string_or_float():
    as_string = parsed(catalog_json(after={**json.loads(catalog_json())["after"], "list_price_eur": "49.95"}))
    as_float = parsed(catalog_json(after={**json.loads(catalog_json())["after"], "list_price_eur": 49.95}))
    assert as_string.after.list_price_eur == as_float.after.list_price_eur == Decimal("49.95")


def test_every_fixture_message_is_a_valid_change():
    assert all(isinstance(parse_catalog_change(raw), ProductChange) for raw in catalog_messages())


def test_truncated_json_is_rejected_as_malformed():
    rejection = parse_catalog_change(catalog_json()[:40])
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.MALFORMED_JSON


@pytest.mark.parametrize("field", ["seq", "op", "changed_at", "sku"])
def test_a_change_without_a_required_field_is_rejected_naming_it(field):
    payload = json.loads(catalog_json())
    del payload[field]
    rejection = parse_catalog_change(json.dumps(payload))
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.MISSING_FIELD
    assert field in rejection.detail


def test_an_insert_or_update_without_attributes_is_rejected():
    rejection = parse_catalog_change(catalog_json(op="U", after=None))
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.MISSING_FIELD
    assert "after" in rejection.detail


def test_an_attribute_missing_from_after_is_rejected_naming_it():
    payload = json.loads(catalog_json())
    del payload["after"]["family"]
    rejection = parse_catalog_change(json.dumps(payload))
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.MISSING_FIELD
    assert "family" in rejection.detail


@pytest.mark.parametrize(
    "raw",
    [
        catalog_json(op="X"),
        catalog_json(seq="first"),
        catalog_json(changed_at="2026-08-01T00:56:42"),  # no offset
        catalog_json(changed_at="soon"),
        catalog_json(after={**json.loads(catalog_json())["after"], "list_price_eur": "cheap"}),
        "[]",
        '"text"',
    ],
)
def test_an_unparseable_change_is_rejected_as_invalid(raw):
    rejection = parse_catalog_change(raw)
    assert isinstance(rejection, Rejection)
    assert rejection.reason is RejectReason.INVALID_VALUE


# --- the timeline of one SKU ---


def test_a_sku_with_no_change_is_unknown():
    assert ProductTimeline().product_at(SKU, at(12)) is None
    assert timeline_of(make_change(1, "I", at(9))).product_at("OTHER-SKU", at(12)) is None


def test_a_product_is_unknown_before_its_first_change():
    timeline = timeline_of(make_change(1, "I", at(9)))
    assert timeline.product_at(SKU, at(8, 59)) is None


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


def test_the_sku_decides_which_history_is_read():
    timeline = timeline_of(
        make_change(1, "I", at(9), sku="A", family="CAMISAS"),
        make_change(2, "I", at(9), sku="B", family="ZAPATOS"),
    )
    assert timeline.product_at("A", at(10)).attrs.family == "CAMISAS"
    assert timeline.product_at("B", at(10)).attrs.family == "ZAPATOS"


def test_a_delete_closes_the_current_version_but_the_history_stays_queryable():
    timeline = timeline_of(make_change(1, "I", at(9)), make_change(2, "D", at(11)))
    before = timeline.product_at(SKU, at(10))
    assert before == ProductVersion(make_attrs(), at(9), at(11))
    assert timeline.product_at(SKU, at(11)) is None
    assert timeline.product_at(SKU, at(23)) is None


def test_a_sku_inserted_again_after_a_delete_is_known_again_from_then_on():
    timeline = timeline_of(
        make_change(1, "I", at(9)),
        make_change(2, "D", at(11)),
        make_change(3, "I", at(13), family="PUNTO"),
    )
    assert timeline.product_at(SKU, at(12)) is None
    assert timeline.product_at(SKU, at(13)).attrs.family == "PUNTO"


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


def test_changed_at_orders_the_changes_even_when_seq_disagrees():
    timeline = timeline_of(
        make_change(9, "I", at(9), family="OLD"),
        make_change(3, "U", at(11), family="NEW"),  # lower seq but later changed_at
    )
    assert timeline.product_at(SKU, at(12)).attrs.family == "NEW"


def test_seq_breaks_a_tie_on_changed_at():
    first, second = make_change(1, "U", at(9), family="FIRST"), make_change(2, "U", at(9), family="SECOND")
    assert timeline_of(first, second).product_at(SKU, at(10)).attrs.family == "SECOND"
    assert timeline_of(second, first).product_at(SKU, at(10)).attrs.family == "SECOND"


def test_applying_the_same_change_twice_is_the_same_as_once():
    change = make_change(1, "I", at(9))
    timeline = timeline_of(change, change)
    assert timeline.product_at(SKU, at(12)) == ProductVersion(make_attrs(), at(9), None)


def test_a_late_delete_closes_the_versions_after_it():
    timeline = timeline_of(make_change(1, "I", at(9)), make_change(3, "U", at(13), family="LATE"))
    timeline.apply(make_change(2, "D", at(11)))
    assert timeline.product_at(SKU, at(10)).valid_to == at(11)
    assert timeline.product_at(SKU, at(12)) is None
    assert timeline.product_at(SKU, at(14)).attrs.family == "LATE"


def test_the_fixture_history_gives_the_same_answers_in_publish_order_and_shuffled():
    messages = catalog_messages()
    shuffled = random.Random(7).sample(messages, k=len(messages))
    ordered, scrambled = (timeline_of(*(parsed(m) for m in ms)) for ms in (messages, shuffled))
    skus = {parsed(m).sku for m in messages}
    instants = [
        datetime(2026, 8, 1, tzinfo=UTC),
        datetime(2026, 10, 19, 6, tzinfo=UTC),
        datetime(2026, 12, 1, tzinfo=UTC),
    ]
    for sku, instant in itertools.product(skus, instants):
        assert ordered.product_at(sku, instant) == scrambled.product_at(sku, instant)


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


def test_a_deleted_sku_in_the_fixture_is_known_until_its_delete_and_unknown_after():
    sku, deleted_at = "819680-700-45", datetime(2026, 11, 5, 4, tzinfo=UTC)
    timeline = fixture_timeline()
    assert timeline.product_at(
        sku, datetime(2026, 11, 5, 3, 59, 59, tzinfo=UTC)
    ).attrs.list_price_eur == Decimal("60.95")
    assert timeline.product_at(sku, deleted_at) is None
    assert timeline.product_at(sku, datetime(2026, 8, 2, tzinfo=UTC)).attrs.list_price_eur == Decimal("86.95")


def test_a_redelivered_fixture_change_does_not_close_its_own_version():
    sku = "188503-802-37"  # published twice with the same seq
    version = fixture_timeline().product_at(sku, datetime(2026, 12, 1, tzinfo=UTC))
    assert version is not None
    assert version.valid_to is None


# --- lookup for a sale: a sale is never lost because the catalog knew the SKU late or dropped it ---


def test_a_sale_before_the_first_version_gets_the_first_version():
    timeline = timeline_of(
        make_change(1, "I", at(9), family="FIRST"), make_change(2, "U", at(11), family="SECOND")
    )
    assert timeline.product_at(SKU, at(8)) is None
    assert timeline.product_for_sale(SKU, at(8)) == timeline.product_at(SKU, at(9))
    assert timeline.product_for_sale(SKU, at(8)).attrs.family == "FIRST"


def test_a_sale_inside_a_version_gets_the_same_answer_as_the_strict_lookup():
    timeline = timeline_of(make_change(1, "I", at(9)), make_change(2, "U", at(11), family="B"))
    for instant in (at(9), at(10, 59), at(11), at(23)):
        assert timeline.product_for_sale(SKU, instant) == timeline.product_at(SKU, instant)


def test_a_sale_after_a_delete_gets_the_last_known_version():
    timeline = timeline_of(make_change(1, "I", at(9), family="LAST"), make_change(2, "D", at(11)))
    assert timeline.product_at(SKU, at(12)) is None
    assert timeline.product_for_sale(SKU, at(12)) == timeline.product_at(SKU, at(10))


def test_a_sale_between_a_delete_and_a_new_insert_gets_the_version_before_the_delete():
    timeline = timeline_of(
        make_change(1, "I", at(9), family="OLD"),
        make_change(2, "D", at(11)),
        make_change(3, "I", at(13), family="NEW"),
    )
    assert timeline.product_for_sale(SKU, at(12)).attrs.family == "OLD"
    assert timeline.product_for_sale(SKU, at(13)).attrs.family == "NEW"


def test_a_sale_of_a_sku_without_history_has_no_version():
    assert ProductTimeline().product_for_sale(SKU, at(12)) is None
    assert timeline_of(make_change(1, "I", at(9))).product_for_sale("OTHER-SKU", at(12)) is None


def test_a_sku_with_only_a_delete_has_no_history():
    assert timeline_of(make_change(1, "D", at(9))).product_for_sale(SKU, at(12)) is None


def test_a_sale_that_arrives_before_the_catalog_insert_is_kept_with_the_first_attributes():
    (line, *_) = parse_ticket(ticket_message("sale_before_catalog_insert"))
    timeline = fixture_timeline()
    assert timeline.product_at(line.sku, line.event_ts) is None
    version = timeline.product_for_sale(line.sku, line.event_ts)
    assert version.attrs.family == "VESTIDOS"
    assert version.attrs.list_price_eur == Decimal("43.95")
    assert line.event_ts < version.valid_from


def test_a_fixture_sale_after_the_delete_gets_the_last_known_price():
    version = fixture_timeline().product_for_sale("819680-700-45", datetime(2026, 12, 1, tzinfo=UTC))
    assert version.attrs.list_price_eur == Decimal("60.95")
