import copy
import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from retail.domain.models import Channel, LineType, Rejection, RejectReason, TicketLine
from retail.domain.tickets import parse_ticket
from tests.unit.fixtures import ticket_message

BASE = {
    "ticket_id": "ES-MAD-001-20261001-00001",
    "version": 1,
    "exported_at": "2026-10-02T02:00:00Z",
    "ticket_type": "SALE",
    "store_code": "ES-MAD-001",
    "ts": "2026-10-01T12:00:00Z",
    "currency": "EUR",
    "channel": "STORE",
    "customer": None,
    "lines": [
        {
            "line_no": 1,
            "sku": "111111-800-M",
            "qty": 2,
            "unit_price": 10.0,
            "discount": 0.0,
            "gross_amount": 20.0,
            "net_amount": 16.53,
            "tax_amount": 3.47,
        }
    ],
}


def ticket_json(**top: object) -> str:
    return json.dumps({**copy.deepcopy(BASE), **top})


def line_json(**line: object) -> str:
    return ticket_json(lines=[{**BASE["lines"][0], **line}])


def lines_of(raw: str | bytes) -> list[TicketLine]:
    result = parse_ticket(raw)
    assert isinstance(result, list), result
    return result


def rejection_of(raw: str | bytes) -> Rejection:
    result = parse_ticket(raw)
    assert isinstance(result, Rejection), result
    return result


# --- rejected input is reported with a reason, never raised ---


def test_truncated_json_is_rejected_as_malformed():
    assert rejection_of(ticket_message("malformed_json")).reason is RejectReason.MALFORMED_JSON


def test_heartbeat_is_not_a_ticket():
    assert rejection_of(ticket_message("heartbeat")).reason is RejectReason.NOT_A_TICKET


@pytest.mark.parametrize("raw", ["[]", "null"])
def test_json_that_is_not_an_object_is_not_a_ticket(raw):
    assert rejection_of(raw).reason is RejectReason.NOT_A_TICKET


@pytest.mark.parametrize("field", ["version", "ts", "lines"])
def test_a_ticket_without_a_required_field_is_rejected_naming_it(field):
    payload = json.loads(ticket_json())
    del payload[field]
    rejection = rejection_of(json.dumps(payload))
    assert rejection.reason is RejectReason.MISSING_FIELD
    assert field in rejection.detail


@pytest.mark.parametrize("field", ["sku", "net_amount"])
def test_a_line_without_a_required_field_is_rejected_naming_it(field):
    payload = json.loads(ticket_json())
    del payload["lines"][0][field]
    rejection = rejection_of(json.dumps(payload))
    assert rejection.reason is RejectReason.MISSING_FIELD
    assert field in rejection.detail


@pytest.mark.parametrize(
    "raw",
    [
        ticket_json(ticket_type="EXCHANGE"),
        ticket_json(ts="2026-10-01T12:00:00"),  # no offset: not an instant
        ticket_json(lines=["not an object"]),
        line_json(net_amount="abc"),
        line_json(net_amount="NaN"),
        line_json(qty=1.5),
    ],
)
def test_an_unparseable_value_rejects_the_ticket_as_invalid(raw):
    assert rejection_of(raw).reason is RejectReason.INVALID_VALUE


# --- a valid sale ---


def test_a_sale_becomes_one_normalized_line_per_ticket_line():
    (line,) = lines_of(ticket_message("sale_float"))
    assert line == TicketLine(
        ticket_id="ES-VGO-001-20261007-00062",
        line_no=1,
        line_type=LineType.SALE,
        store_code="ES-VGO-001",
        sku="723088-802-S",
        quantity=2,
        net_amount_local=Decimal("62.73"),
        currency="EUR",
        channel=Channel.STORE,
        event_ts=datetime(2026, 10, 7, 16, 27, 51, tzinfo=UTC),
        version=1,
        exported_at=datetime(2026, 10, 8, 2, 46, tzinfo=UTC),
    )


# --- numbers are parsed by value into Decimal ---


def test_a_float_amount_is_read_from_its_text_not_its_binary_value():
    assert lines_of(line_json(net_amount=1.1))[0].net_amount_local == Decimal("1.1")


def test_a_decimal_comma_is_accepted():
    assert lines_of(line_json(net_amount="62,73"))[0].net_amount_local == Decimal("62.73")


# --- channel and timestamps ---


def test_a_ticket_without_channel_is_a_store_sale():
    assert {line.channel for line in lines_of(ticket_message("sale_no_channel"))} == {Channel.STORE}


# --- returns and empty lines ---


def test_a_return_has_positive_quantity_and_amount_with_line_type_return():
    raw = ticket_message("return_pre_period")
    source_line = json.loads(raw)["lines"][0]
    assert source_line["qty"] < 0 and source_line["net_amount"] < 0
    (line,) = lines_of(raw)
    assert line.line_type is LineType.RETURN
    assert line.quantity == -source_line["qty"]
    assert line.net_amount_local == Decimal("46.24")


def test_lines_with_zero_quantity_are_dropped():
    assert [line.line_no for line in lines_of(ticket_message("sale_qty_zero"))] == [2]
