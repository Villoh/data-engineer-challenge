from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from retail.domain.enrichment import ReferenceData, enrich_line
from retail.domain.models import (
    Channel,
    EnrichedLine,
    FxRate,
    LineType,
    Rejection,
    RejectReason,
    TicketLine,
)
from retail.domain.products import ProductTimeline, parse_catalog_change
from retail.domain.stores import build_store_timeline
from retail.domain.tickets import parse_ticket
from tests.unit.fixtures import (
    catalog_messages,
    fx_rates,
    make_change,
    make_line,
    make_store,
    store_snapshots,
    ticket_cases,
    ticket_message,
    ticket_messages,
)


def fixture_reference() -> ReferenceData:
    products = ProductTimeline()
    for raw in catalog_messages():
        change = parse_catalog_change(raw)
        assert not isinstance(change, Rejection), change
        products.apply(change)
    return ReferenceData(build_store_timeline(store_snapshots()), products, fx_rates())


def fixture_lines(case: str) -> list[TicketLine]:
    lines = parse_ticket(ticket_message(case))
    assert isinstance(lines, list), lines
    return lines


def enriched(line: TicketLine, ref: ReferenceData) -> EnrichedLine:
    result = enrich_line(line, ref)
    assert isinstance(result, EnrichedLine), result
    return result


def rejected(line: TicketLine, ref: ReferenceData) -> RejectReason:
    result = enrich_line(line, ref)
    assert isinstance(result, Rejection), result
    return result.reason


def reference(
    *,
    stores: dict[date, list] | None = None,
    changes: list | None = None,
    rates: list[FxRate] | None = None,
) -> ReferenceData:
    """A small synthetic reference: one Madrid store, one SKU, EUR only unless rates are given."""
    products = ProductTimeline()
    for change in changes if changes is not None else [make_change(1, "I", datetime(2026, 1, 1, tzinfo=UTC))]:
        products.apply(change)
    snapshots = stores if stores is not None else {date(2026, 1, 1): [make_store()]}
    return ReferenceData(build_store_timeline(snapshots), products, rates or [])


# --- the enriched line ---


def test_a_euro_sale_carries_the_enriched_attributes_of_its_business_date_and_instant():
    (line,) = fixture_lines("sale_float")
    assert enriched(line, fixture_reference()) == EnrichedLine(
        ticket_id="ES-VGO-001-20261007-00062",
        line_no=1,
        line_type=LineType.SALE,
        business_date=date(2026, 10, 7),
        store_code="ES-VGO-001",
        region="IBERIA-NORTE",
        sku="723088-802-S",
        family="CAMISAS",
        list_price_eur=Decimal("37.95"),
        channel=Channel.STORE,
        quantity=2,
        net_amount_local=Decimal("62.73"),
        currency="EUR",
        net_amount_eur=Decimal("62.73"),
        event_ts=datetime(2026, 10, 7, 16, 27, 51, tzinfo=UTC),
    )


def test_a_return_stays_a_positive_return_line():
    (line,) = fixture_lines("return_pre_period")
    result = enriched(line, fixture_reference())
    assert result.line_type is LineType.RETURN
    assert result.net_amount_eur == result.net_amount_local == Decimal("46.24")


def test_a_click_and_collect_line_keeps_its_channel():
    (line,) = fixture_lines("sale_online")
    assert enriched(line, fixture_reference()).channel is Channel.ONLINE


def test_every_fixture_line_enriches_with_two_decimals():
    ref = fixture_reference()
    for case in ticket_cases():
        for raw in ticket_messages(case):
            lines = parse_ticket(raw)
            for line in lines if isinstance(lines, list) else []:
                result = enriched(line, ref)
                assert result.net_amount_eur == result.net_amount_eur.quantize(Decimal("0.01")), case


# --- money ---


def test_a_local_amount_is_divided_by_the_rate_of_the_last_published_day():
    line = fixture_lines("sale_saturday_mx")[0]
    assert line.net_amount_local == Decimal("1412.93")
    # Saturday: the last published MXN rate is Friday's, 19.7370 per EUR.
    assert enriched(line, fixture_reference()).net_amount_eur == Decimal("71.59")


def test_the_rate_is_the_one_of_the_business_date_not_of_the_utc_date():
    (line, *_) = fixture_lines("midnight_mx")  # 02:20 UTC on 10-02 is still 10-01 in Mexico
    result = enriched(line, fixture_reference())
    assert result.business_date == date(2026, 10, 1)
    assert result.net_amount_eur == Decimal("112.61")  # 2240.52 / 19.8967; with the 10-02 rate it is 113.52


def test_the_converted_amount_rounds_half_up_to_two_decimals():
    ref = reference(rates=[FxRate(date(2026, 1, 1), "GBP", Decimal("2"))])
    line = make_line(currency="GBP", net_amount_local=Decimal("0.01"))
    assert enriched(line, ref).net_amount_eur == Decimal("0.01")  # 0.005: half-even would give 0.00
    line = make_line(currency="GBP", net_amount_local=Decimal("0.03"))
    assert enriched(line, ref).net_amount_eur == Decimal("0.02")  # 0.015


def test_eur_needs_no_rate():
    assert enriched(make_line(), reference()).net_amount_eur == Decimal("10.00")


# --- store attributes at the business date ---


@pytest.mark.parametrize(
    ("case", "region"),
    [("region_change_before", "IBERIA-NORTE"), ("region_change_after", "IBERIA-ESTE")],
)
def test_a_sale_gets_the_region_in_force_on_its_business_date(case, region):
    (line, *_) = fixture_lines(case)
    assert enriched(line, fixture_reference()).region == region


def test_the_region_follows_the_local_date_when_the_utc_date_is_still_the_day_before():
    moved = make_store(region="IBERIA-ESTE")
    ref = reference(stores={date(2026, 10, 1): [make_store()], date(2026, 10, 19): [moved]})
    # 23:30 UTC on 10-18 is 01:30 on 10-19 in Madrid (CEST).
    line = make_line(event_ts=datetime(2026, 10, 18, 23, 30, tzinfo=UTC))
    result = enriched(line, ref)
    assert result.business_date == date(2026, 10, 19)
    assert result.region == "IBERIA-ESTE"


def test_a_sale_before_the_first_snapshot_of_its_store_is_kept_with_the_first_region():
    ref = reference(stores={date(2026, 10, 5): [make_store(region="FIRST")]})
    line = make_line(event_ts=datetime(2026, 10, 1, 12, tzinfo=UTC))
    assert enriched(line, ref).region == "FIRST"


# --- product attributes at the event instant ---


@pytest.mark.parametrize(
    ("case", "price"),
    [("price_change_before", Decimal("49.95")), ("price_change_after", Decimal("34.95"))],
)
def test_a_sale_gets_the_list_price_in_force_at_its_instant(case, price):
    line = next(line for line in fixture_lines(case) if line.sku == "295872-800-M")
    assert enriched(line, fixture_reference()).list_price_eur == price


@pytest.mark.parametrize(
    ("case", "family"),
    [("family_change_before", "CAMISAS"), ("family_change_after", "SOBRECAMISAS")],
)
def test_a_sale_gets_the_family_in_force_at_its_instant(case, family):
    line = next(line for line in fixture_lines(case) if line.sku == "774654-250-XS")
    assert enriched(line, fixture_reference()).family == family


def test_the_product_is_looked_up_at_the_instant_not_at_the_business_date():
    ref = reference(
        changes=[
            make_change(1, "I", datetime(2026, 1, 1, tzinfo=UTC), list_price_eur=Decimal("20.00")),
            make_change(2, "U", datetime(2026, 10, 19, 6, tzinfo=UTC), list_price_eur=Decimal("15.00")),
        ]
    )
    # 23:00 UTC on 10-18 is 10-19 in Madrid: the business date is the day of the change, but the
    # instant is still before it.
    line = make_line(event_ts=datetime(2026, 10, 18, 23, tzinfo=UTC))
    result = enriched(line, ref)
    assert result.business_date == date(2026, 10, 19)
    assert result.list_price_eur == Decimal("20.00")


def test_a_sale_before_the_catalog_insert_is_kept_with_the_first_attributes():
    (line,) = fixture_lines("sale_before_catalog_insert")
    result = enriched(line, fixture_reference())
    assert (result.family, result.list_price_eur) == ("VESTIDOS", Decimal("43.95"))


def test_a_sale_after_the_sku_was_deleted_is_kept_with_the_last_known_attributes():
    ref = reference(
        changes=[
            make_change(1, "I", datetime(2026, 1, 1, tzinfo=UTC), family="LAST"),
            make_change(2, "D", datetime(2026, 2, 1, tzinfo=UTC)),
        ]
    )
    assert enriched(make_line(), ref).family == "LAST"


# --- rejections ---


def test_a_store_without_any_history_is_rejected():
    assert rejected(make_line(store_code="XX-XXX-999"), reference()) is RejectReason.UNKNOWN_STORE


def test_a_sku_without_any_history_is_rejected():
    assert rejected(make_line(sku="NO-SUCH-SKU"), reference()) is RejectReason.UNKNOWN_PRODUCT


def test_a_currency_without_a_rate_on_or_before_the_business_date_is_rejected():
    ref = reference(rates=[FxRate(date(2026, 10, 5), "GBP", Decimal("0.87"))])
    line = make_line(currency="GBP", event_ts=datetime(2026, 10, 1, 12, tzinfo=UTC))
    assert rejected(line, ref) is RejectReason.NO_FX_RATE
    assert rejected(make_line(currency="USD"), ref) is RejectReason.NO_FX_RATE


def test_the_store_is_checked_before_the_product_and_the_product_before_the_rate():
    ref = reference()
    assert rejected(make_line(store_code="XX", sku="NO", currency="USD"), ref) is RejectReason.UNKNOWN_STORE
    assert rejected(make_line(sku="NO", currency="USD"), ref) is RejectReason.UNKNOWN_PRODUCT
