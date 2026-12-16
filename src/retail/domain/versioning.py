"""Keep one line per (ticket, line number): the latest correction."""

from __future__ import annotations

from collections.abc import Iterable

from retail.domain.models import TicketLine


def latest_versions(lines: Iterable[TicketLine]) -> list[TicketLine]:
    """Highest version wins, a tie goes to the latest export. Redeliveries collapse."""
    latest: dict[tuple[str, int], TicketLine] = {}
    for line in lines:
        key = (line.ticket_id, line.line_no)
        current = latest.get(key)
        if current is None or (line.version, line.exported_at) > (current.version, current.exported_at):
            latest[key] = line
    return list(latest.values())
