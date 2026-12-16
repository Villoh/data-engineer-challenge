"""Parse one pos-a ticket message into normalized lines, or reject it with a reason."""

from __future__ import annotations

from retail.domain import fields
from retail.domain.models import Channel, LineType, Rejection, RejectReason, TicketLine


def parse_ticket(raw: bytes | str) -> list[TicketLine] | Rejection:
    """Lines of a ticket without the qty 0 ones (possibly none), or why the message is not usable."""
    try:
        return _parse(raw)
    except fields.Rejected as rejected:
        return rejected.rejection


def _parse(raw: bytes | str) -> list[TicketLine]:
    ticket = fields.load_json(raw)
    if not isinstance(ticket, dict) or "ticket_id" not in ticket:
        raise fields.Rejected(RejectReason.NOT_A_TICKET, "no ticket_id")

    line_type = fields.enum_of(LineType, fields.text(ticket, "ticket_type"), "ticket_type")
    channel = fields.enum_of(Channel, ticket.get("channel", Channel.STORE), "channel")
    raw_lines = fields.field(ticket, "lines")
    if not isinstance(raw_lines, list) or not all(isinstance(line, dict) for line in raw_lines):
        raise fields.Rejected(RejectReason.INVALID_VALUE, "lines is not a list of objects")

    common = {
        "ticket_id": fields.text(ticket, "ticket_id"),
        "line_type": line_type,
        "store_code": fields.text(ticket, "store_code"),
        "currency": fields.text(ticket, "currency"),
        "channel": channel,
        "event_ts": fields.instant(ticket, "ts"),
        "version": fields.integer(ticket, "version"),
        "exported_at": fields.instant(ticket, "exported_at"),
    }
    lines = []
    for raw_line in raw_lines:
        quantity = fields.integer(raw_line, "qty")
        if quantity == 0:
            continue
        lines.append(
            TicketLine(
                line_no=fields.integer(raw_line, "line_no"),
                sku=fields.text(raw_line, "sku"),
                # Returns arrive negative; the line type carries the direction.
                quantity=abs(quantity),
                net_amount_local=abs(fields.decimal(raw_line, "net_amount")),
                **common,
            )
        )
    return lines
