"""The enrichment loop: tickets in, enriched lines out to sales.enriched, at-least-once.

Output is idempotent by key (ticket_id-line_no, the last message wins), so replaying is always safe.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from retail.application.enrichment.message import encode_enriched
from retail.application.enrichment.reference import ReferenceFeed
from retail.application.enrichment.rejected import encode_rejected
from retail.domain.enrichment import enrich_line
from retail.domain.models import EnrichedLine, Rejection, RejectReason, TicketLine
from retail.domain.products import parse_catalog_change
from retail.domain.tickets import parse_ticket
from retail.domain.versioning import latest_versions
from retail.ports.events import EventPublisher, EventStream, Message, PublishError
from retail.ports.rejections import RejectionSink

logger = logging.getLogger(__name__)

type LineKey = tuple[str, int]


@dataclass(slots=True)
class _Unsettled:
    """A line that may still change: its business day may not be published yet, or its SKU may not be
    in the catalog yet (the source can publish a catalog insert days after the sales of that SKU).

    `last` is the outcome of the latest attempt: what was published, or why nothing was.
    """

    line: TicketLine
    source: Message  # kept to publish the original payload if the rejection turns out to be final
    last: EnrichedLine | Rejection | None = None


def _ref(message: Message) -> str:
    return f"{message.topic}:{message.partition}:{message.offset}"


def _utcnow() -> datetime:
    return datetime.now(UTC)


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
        rejections: RejectionSink | None = None,
        clock: Callable[[], datetime] = _utcnow,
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
        self._overflowed = False
        self._rejections, self._clock = rejections, clock
        self._rejected_here: set[str] = set()  # keys seen since the last flush: one per source message
        self._queued = 0
        self.published = 0
        self.rejected: Counter[RejectReason] = Counter()
        self.rejects_published = 0
        self.reject_publish_failures = 0

    @property
    def waiting_for_product(self) -> int:
        return sum(
            isinstance(item.last, Rejection) and item.last.reason is RejectReason.UNKNOWN_PRODUCT
            for item in self._unsettled.values()
        )

    def start(self) -> None:
        self._reference.load()
        self._apply_catalog()

    def step(self) -> None:
        """One cycle. Offsets are committed only after the flush, and never while a line may still change."""
        messages = self._tickets.poll(timeout_s=self._poll_timeout_s)
        # Tickets first, catalog second: the source flushes a catalog event before any ticket that
        # needs it, so a ticket read now always finds its catalog events once the topic is drained.
        reference_moved = self._reference.refresh()
        changed_skus = self._apply_catalog()
        before = self.published
        if reference_moved or changed_skus:
            self._resettle(None if reference_moved else changed_skus)
        self._process(messages)
        if self.published > before:
            self._publisher.flush()
        self._flush_rejections()
        # A line that is not committed past is recomputed by the replay after a restart.
        if self._unsettled or self._overflowed:
            logger.info("unsettled lines=%d as_of=%s", len(self._unsettled), self._reference.as_of)
            if waiting := self.waiting_for_product:
                logger.warning("awaiting product in the catalog lines=%d", waiting)
        else:
            self._tickets.commit()

    def close(self) -> None:
        self._tickets.close()
        self._catalog.close()

    def _apply_catalog(self) -> set[str]:
        """Apply every pending catalog change. Returns the SKUs it touched."""
        # The catalog group never commits, so every start replays the topic from the beginning.
        changed: set[str] = set()
        while not self._catalog.caught_up():
            for message in self._catalog.poll(timeout_s=self._poll_timeout_s):
                change = parse_catalog_change(message.value or b"")
                if isinstance(change, Rejection):
                    self._reject(change, message)
                else:
                    self._reference.products.apply(change)
                    changed.add(change.sku)
        return changed

    def _process(self, messages: list[Message]) -> None:
        refs: dict[TicketLine, Message] = {}
        for message in messages:
            parsed = parse_ticket(message.value or b"")
            if isinstance(parsed, Rejection):
                self._reject(parsed, message)
                continue
            for line in parsed:
                refs[line] = message
        for line in latest_versions(refs):
            key = (line.ticket_id, line.line_no)
            handled = self._versions.get(key)
            if handled is not None and handled >= (line.version, line.exported_at):
                continue  # a redelivery or an older version than the one we already handled
            self._versions[key] = (line.version, line.exported_at)
            self._unsettled.pop(key, None)
            item = _Unsettled(line, refs[line])
            if self._evaluate(item):
                self._keep(item)

    def _resettle(self, skus: set[str] | None) -> None:
        """The source clock or the catalog moved: lines enriched with partial reference data get the complete
        one. `skus` limits it to the lines of those SKUs; None means every line."""
        for key, item in list(self._unsettled.items()):
            if (skus is None or item.line.sku in skus) and not self._evaluate(item):
                del self._unsettled[key]

    def _evaluate(self, item: _Unsettled) -> bool:
        """Publish what the line is now, if it changed. True when it must be kept for a later retry."""
        result = enrich_line(item.line, self._reference.data)
        if isinstance(result, Rejection):
            # Never final for a SKU: its catalog insert may simply not be published yet.
            if result.reason is not RejectReason.UNKNOWN_PRODUCT and self._is_settled(item.line):
                self._reject(result, item.source)
                return False
        elif result != item.last:
            self._publish(result)
        item.last = result
        return isinstance(result, Rejection) or not self._is_settled(item.line)

    def _keep(self, item: _Unsettled) -> None:
        if len(self._unsettled) >= self._max_unsettled:
            # Not tracked, so not corrected or retried: nothing is committed again until a restart replays it.
            logger.warning("unsettled set is full, this line is not tracked ref=%s", _ref(item.source))
            self._overflowed = True
            return
        self._unsettled[(item.line.ticket_id, item.line.line_no)] = item

    def _is_settled(self, line: TicketLine) -> bool:
        """Reference data exists for days before as_of; a business date is within a day of the UTC date."""
        return line.event_ts.date() + timedelta(days=1) < self._reference.as_of

    def _publish(self, line: EnrichedLine) -> None:
        self._publisher.publish(self._topic, line.key, encode_enriched(line))
        self.published += 1

    def _reject(self, rejection: Rejection, source: Message) -> None:
        self.rejected[rejection.reason] += 1
        logger.warning(
            "rejected reason=%s ref=%s detail=%s", rejection.reason, _ref(source), rejection.detail
        )
        if self._rejections is None:
            return
        key, value = encode_rejected(rejection, source, self._clock())
        if key in self._rejected_here:
            return  # another line of the same message
        self._rejected_here.add(key)
        try:
            self._rejections.publish(key, value)
            self._queued += 1
        except PublishError as error:
            self.reject_publish_failures += 1
            logger.error("reject not published, the enriched flow goes on ref=%s error=%s", key, error)

    def _flush_rejections(self) -> None:
        """Never raises and never holds the commit: a lost reject is counted and logged."""
        if self._rejections is None or not self._rejected_here:
            return
        queued = self._queued
        self._rejected_here.clear()
        self._queued = 0
        try:
            lost = self._rejections.flush() if queued else 0
        except PublishError as error:
            lost = queued
            logger.error("reject flush failed error=%s", error)
        if lost:
            logger.error("rejects not delivered count=%d", lost)
        self.reject_publish_failures += lost
        self.rejects_published += max(queued - lost, 0)
