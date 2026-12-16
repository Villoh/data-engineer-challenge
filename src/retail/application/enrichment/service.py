"""The enrichment loop: tickets in, enriched lines out to sales.enriched, at-least-once.

Output is idempotent by key (ticket_id-line_no, the last message wins), so replaying is always safe.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from retail.application.enrichment.message import encode_enriched
from retail.application.enrichment.reference import ReferenceFeed
from retail.domain.enrichment import enrich_line
from retail.domain.models import EnrichedLine, Rejection, RejectReason, TicketLine
from retail.domain.products import parse_catalog_change
from retail.domain.tickets import parse_ticket
from retail.domain.versioning import latest_versions
from retail.ports.events import EventPublisher, EventStream, Message

logger = logging.getLogger(__name__)

type LineKey = tuple[str, int]


@dataclass(slots=True)
class _Unsettled:
    """A line whose business day the source may not have published yet.

    `enriched` is what was published meanwhile, None when the line could not be enriched yet.
    """

    line: TicketLine
    ref: str
    enriched: EnrichedLine | None


def _ref(message: Message) -> str:
    return f"{message.topic}:{message.partition}:{message.offset}"


class EnrichmentService:
    def __init__(
        self,
        tickets: EventStream,
        catalog: EventStream,
        publisher: EventPublisher,
        reference: ReferenceFeed,
        *,
        topic: str = "sales.enriched",
        poll_timeout_s: float = 1.0,
        max_unsettled: int = 100_000,
    ) -> None:
        self._tickets, self._catalog, self._publisher, self._reference = (
            tickets,
            catalog,
            publisher,
            reference,
        )
        self._topic, self._poll_timeout_s, self._max_unsettled = topic, poll_timeout_s, max_unsettled
        # shortcut: one entry per line seen since start, ~100 bytes each; bound it (or use a changelog
        # topic) if the stream must run for months over millions of lines.
        self._versions: dict[LineKey, tuple[int, datetime]] = {}
        self._unsettled: dict[LineKey, _Unsettled] = {}
        self.published = 0
        self.rejected: Counter[RejectReason] = Counter()

    def start(self) -> None:
        self._reference.load()
        self._apply_catalog()

    def step(self) -> None:
        """One cycle. Offsets are committed only after the flush, and never while a line may still change."""
        messages = self._tickets.poll(timeout_s=self._poll_timeout_s)
        # Tickets first, catalog second: the source flushes a catalog event before any ticket that
        # needs it, so a ticket read now always finds its catalog events once the topic is drained.
        reference_moved = self._reference.refresh()
        self._apply_catalog()
        before = self.published
        if reference_moved:
            self._resettle()
        self._process(messages)
        if self.published > before:
            self._publisher.flush()
        if self._unsettled:
            logger.info("unsettled lines=%d as_of=%s", len(self._unsettled), self._reference.as_of)
        else:
            self._tickets.commit()

    def close(self) -> None:
        self._tickets.close()
        self._catalog.close()

    def _apply_catalog(self) -> None:
        # The catalog group never commits, so every start replays the topic from the beginning.
        while not self._catalog.caught_up():
            for message in self._catalog.poll(timeout_s=self._poll_timeout_s):
                change = parse_catalog_change(message.value or b"")
                if isinstance(change, Rejection):
                    self._reject(change, _ref(message))
                else:
                    self._reference.products.apply(change)

    def _process(self, messages: list[Message]) -> None:
        refs: dict[TicketLine, str] = {}
        for message in messages:
            parsed = parse_ticket(message.value or b"")
            if isinstance(parsed, Rejection):
                self._reject(parsed, _ref(message))
                continue
            for line in parsed:
                refs[line] = _ref(message)
        for line in latest_versions(refs):
            key = (line.ticket_id, line.line_no)
            handled = self._versions.get(key)
            if handled is not None and handled >= (line.version, line.exported_at):
                continue  # a redelivery or an older version than the one we already handled
            self._versions[key] = (line.version, line.exported_at)
            self._unsettled.pop(key, None)
            self._handle(_Unsettled(line, refs[line], None))

    def _handle(self, item: _Unsettled) -> None:
        result = enrich_line(item.line, self._reference.data)
        settled = self._is_settled(item.line)
        if isinstance(result, Rejection):
            if settled:
                self._reject(result, item.ref)
            else:
                self._keep(item)
            return
        self._publish(result)
        if not settled:
            item.enriched = result
            self._keep(item)

    def _resettle(self) -> None:
        """The source clock moved: lines enriched with partial reference data get the complete one."""
        for key, item in list(self._unsettled.items()):
            result = enrich_line(item.line, self._reference.data)
            settled = self._is_settled(item.line)
            if isinstance(result, Rejection):
                if settled:
                    self._reject(result, item.ref)
                    del self._unsettled[key]
                continue
            if result != item.enriched:
                self._publish(result)
                item.enriched = result
            if settled:
                del self._unsettled[key]

    def _keep(self, item: _Unsettled) -> None:
        if len(self._unsettled) >= self._max_unsettled:
            logger.warning("unsettled set is full, this line will not be corrected ref=%s", item.ref)
            return
        self._unsettled[(item.line.ticket_id, item.line.line_no)] = item

    def _is_settled(self, line: TicketLine) -> bool:
        """Reference data exists for every day before as_of; a business date is within a day of the UTC date."""
        return line.event_ts.date() + timedelta(days=1) < self._reference.as_of

    def _publish(self, line: EnrichedLine) -> None:
        self._publisher.publish(self._topic, line.key, encode_enriched(line))
        self.published += 1

    def _reject(self, rejection: Rejection, ref: str) -> None:
        self.rejected[rejection.reason] += 1
        logger.warning("rejected reason=%s ref=%s detail=%s", rejection.reason, ref, rejection.detail)
