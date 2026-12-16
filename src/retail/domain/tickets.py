"""Parse one pos-a ticket message into normalized lines, or reject it with a reason."""

from __future__ import annotations

from retail.domain import parsing
from retail.domain.models import Channel, LineType, Rejection, RejectReason, TicketLine


def parse_ticket(raw: bytes | str) -> list[TicketLine] | Rejection:
    """Lines of a ticket without the qty 0 ones (possibly none), or why the message is not usable."""
    try:
        return _parse(raw)
    except parsing.Rejected as rejected:
        return rejected.rejection


def _parse(raw: bytes | str) -> list[TicketLine]:
    ticket = parsing.load_json(raw)
    if not isinstance(ticket, dict) or "ticket_id" not in ticket:
        raise parsing.Rejected(RejectReason.NOT_A_TICKET, "no ticket_id")

    line_type = parsing.enum_of(LineType, parsing.text(ticket, "ticket_type"), "ticket_type")
    channel = parsing.enum_of(Channel, ticket.get("channel", Channel.STORE), "channel")
    raw_lines = parsing.field(ticket, "lines")
    if not isinstance(raw_lines, list) or not all(isinstance(line, dict) for line in raw_lines):
        raise parsing.Rejected(RejectReason.INVALID_VALUE, "lines is not a list of objects")

    common = {
        "ticket_id": parsing.text(ticket, "ticket_id"),
        "line_type": line_type,
        "store_code": parsing.text(ticket, "store_code"),
        "currency": parsing.text(ticket, "currency"),
        "channel": channel,
        "event_ts": parsing.instant(ticket, "ts"),
        "version": parsing.integer(ticket, "version"),
        "exported_at": parsing.instant(ticket, "exported_at"),
    }
    lines = []
    for raw_line in raw_lines:
        quantity = parsing.integer(raw_line, "qty")
        if quantity == 0:
            continue
        lines.append(
            TicketLine(
                line_no=parsing.integer(raw_line, "line_no"),
                sku=parsing.text(raw_line, "sku"),
                # Returns arrive negative; the line type carries the direction.
                quantity=abs(quantity),
                net_amount_local=abs(parsing.decimal(raw_line, "net_amount")),
                **common,
            )
        )
    return lines
