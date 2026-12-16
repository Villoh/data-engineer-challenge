"""Parse one pos-a ticket message into normalized lines, or reject it with a reason."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from retail.domain.models import Channel, LineType, Rejection, RejectReason, TicketLine


class _Rejected(Exception):
    def __init__(self, reason: RejectReason, detail: str) -> None:
        super().__init__(detail)
        self.rejection = Rejection(reason, detail)


def parse_ticket(raw: bytes | str) -> list[TicketLine] | Rejection:
    """Lines of a ticket without the qty 0 ones (possibly none), or why the message is not usable."""
    try:
        return _parse(raw)
    except _Rejected as rejected:
        return rejected.rejection


def _parse(raw: bytes | str) -> list[TicketLine]:
    try:
        ticket = json.loads(raw)
    except ValueError as e:  # JSONDecodeError and UnicodeDecodeError
        raise _Rejected(RejectReason.MALFORMED_JSON, str(e)) from e
    if not isinstance(ticket, dict) or "ticket_id" not in ticket:
        raise _Rejected(RejectReason.NOT_A_TICKET, "no ticket_id")

    line_type = _enum(LineType, _text(ticket, "ticket_type"), "ticket_type")
    channel = _enum(Channel, ticket.get("channel", Channel.STORE), "channel")
    raw_lines = _field(ticket, "lines")
    if not isinstance(raw_lines, list) or not all(isinstance(line, dict) for line in raw_lines):
        raise _Rejected(RejectReason.INVALID_VALUE, "lines is not a list of objects")

    common = {
        "ticket_id": _text(ticket, "ticket_id"),
        "line_type": line_type,
        "store_code": _text(ticket, "store_code"),
        "currency": _text(ticket, "currency"),
        "channel": channel,
        "event_ts": _instant(ticket, "ts"),
        "version": _integer(ticket, "version"),
        "exported_at": _instant(ticket, "exported_at"),
    }
    lines = []
    for raw_line in raw_lines:
        quantity = _integer(raw_line, "qty")
        if quantity == 0:
            continue
        lines.append(
            TicketLine(
                line_no=_integer(raw_line, "line_no"),
                sku=_text(raw_line, "sku"),
                # Returns arrive negative; the line type carries the direction.
                quantity=abs(quantity),
                net_amount_local=abs(_decimal(raw_line, "net_amount")),
                **common,
            )
        )
    return lines


def _enum[E: (LineType, Channel)](kind: type[E], value: object, name: str) -> E:
    try:
        return kind(value)
    except ValueError as e:
        raise _Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}") from e


def _field(obj: dict, name: str) -> object:
    if name not in obj:
        raise _Rejected(RejectReason.MISSING_FIELD, name)
    return obj[name]


def _text(obj: dict, name: str) -> str:
    value = _field(obj, name)
    if not isinstance(value, str):
        raise _Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}")
    return value


def _integer(obj: dict, name: str) -> int:
    number = _decimal(obj, name)
    if number != number.to_integral_value():
        raise _Rejected(RejectReason.INVALID_VALUE, f"{name} {number} is not an integer")
    return int(number)


def _decimal(obj: dict, name: str) -> Decimal:
    value = _field(obj, name)
    try:
        # str() because Decimal(float) would keep the binary error. The comma is a decimal separator.
        number = Decimal(str(value).replace(",", "."))
    except InvalidOperation as e:
        raise _Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}") from e
    if not number.is_finite():
        raise _Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}")
    return number


def _instant(obj: dict, name: str) -> datetime:
    value = _text(obj, name)
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as e:
        raise _Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}") from e
    if moment.tzinfo is None:
        raise _Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r} has no offset")
    return moment.astimezone(UTC)
