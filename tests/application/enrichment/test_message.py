from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

from retail.application.enrichment.message import encode_enriched
from retail.domain.models import Channel, EnrichedLine, LineType
from tests.application.enrichment.support import assert_conforms

LINE = EnrichedLine(
    ticket_id="ES-VGO-001-20261007-00062",
    line_no=2,
    line_type=LineType.RETURN,
    business_date=date(2026, 10, 7),
    store_code="ES-VGO-001",
    region="IBERIA-NORTE",
    sku="723088-802-S",
    family="CAMISAS",
    list_price_eur=Decimal("37.95"),
    channel=Channel.ONLINE,
    quantity=2,
    net_amount_local=Decimal("0.10"),
    net_amount_eur=Decimal("12345678.90"),
    currency="EUR",
    event_ts=datetime(2026, 10, 7, 18, 27, 51, tzinfo=timezone(timedelta(hours=2))),
)


def test_the_message_carries_every_field_and_conforms_to_the_published_schema():
    assert assert_conforms(encode_enriched(LINE)) == {
        "ticket_id": "ES-VGO-001-20261007-00062",
        "line_no": 2,
        "line_type": "RETURN",
        "business_date": "2026-10-07",
        "store_code": "ES-VGO-001",
        "region": "IBERIA-NORTE",
        "sku": "723088-802-S",
        "family": "CAMISAS",
        "list_price_eur": Decimal("37.95"),
        "channel": "ONLINE",
        "quantity": 2,
        "net_amount_local": Decimal("0.10"),
        "currency": "EUR",
        "net_amount_eur": Decimal("12345678.90"),
        "event_ts": "2026-10-07T16:27:51Z",
    }


def test_amounts_are_json_numbers_written_exactly_as_the_decimal_with_no_float_artefacts():
    text = encode_enriched(LINE).decode()
    assert '"net_amount_local":0.10' in text.replace(" ", "")
    assert '"net_amount_eur":12345678.90' in text.replace(" ", "")


def test_the_event_instant_is_converted_to_utc():
    other_zone = LINE.event_ts.astimezone(UTC)
    assert assert_conforms(encode_enriched(LINE))["event_ts"] == other_zone.strftime("%Y-%m-%dT%H:%M:%SZ")
