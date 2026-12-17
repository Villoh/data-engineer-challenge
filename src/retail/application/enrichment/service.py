"""The enrichment loop: tickets in, enriched lines out to sales.enriched, at-least-once.

Output is idempotent by key (ticket_id-line_no, the last message wins), so replaying is always safe.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections import Counter
from collections.abc import Callable, Mapping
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
from retail.ports import metrics as m
from retail.ports.events import EventPublisher, EventStream, Message, PublishError, TopicReader
from retail.ports.metrics import Metrics, NoOpMetrics
from retail.ports.rejections import RejectionSink

logger = logging.getLogger(__name__)

type LineKey = tuple[str, int]
type Version = tuple[int, datetime]  # (version, exported_at): the higher one wins

# A sales.enriched message without version headers (an older build) counts as older than any line.
_UNKNOWN_VERSION: Version = (0, datetime.min.replace(tzinfo=UTC))


@dataclass(slots=True)
class _Unsettled:
    """A line that may still change: its business day may not be published yet, or its SKU may not be
    in the catalog yet (the source can publish a catalog insert days after the sales of that SKU).

    `last` is the outcome of the latest attempt: what was published, or why nothing was.
    """

    line: TicketLine
    source: Message  # kept to publish the original payload if the rejection turns out to be final
    since: datetime  # when the line was first seen: the age of a pending line
    last: EnrichedLine | Rejection | None = None


def _ref(message: Message) -> str:
    return f"{message.topic}:{message.partition}:{message.offset}"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _digest(value: bytes) -> bytes:
    return hashlib.blake2b(value, digest_size=16).digest()


def _version_headers(line: TicketLine) -> dict[str, bytes]:
    return {"version": str(line.version).encode(), "exported_at": line.exported_at.isoformat().encode()}


def _version_of(headers: Mapping[str, bytes]) -> Version:
    try:
        exported_at = datetime.fromisoformat(headers["exported_at"].decode())
        version = int(headers["version"])
    except (KeyError, ValueError):
        return _UNKNOWN_VERSION
    return (version, exported_at) if exported_at.tzinfo is not None else _UNKNOWN_VERSION


def _line_key(key: bytes) -> LineKey | None:
    try:
        ticket_id, _, line_no = key.decode("ascii").rpartition("-")
    except UnicodeDecodeError:
        return None  # not one of ours: restoring state skips what it cannot read
    return (ticket_id, int(line_no)) if ticket_id and line_no.isdigit() else None


# Reasons a line can wait for: reference data that may still arrive.
_PENDING_REASONS = (RejectReason.UNKNOWN_PRODUCT, RejectReason.UNKNOWN_STORE, RejectReason.NO_FX_RATE)
_CAUGHT_UP_EVERY_S = 5.0  # asking the broker for watermarks is a round trip: not on every cycle
# Per-cycle costs (catalog watermark check, flush, commit) are amortized over this many tickets;
# 2000 drained a 20-day backlog ~1.5x faster than 500, more gave nothing.
_BATCH = 2000


class EnrichmentService:
    def __init__(
        self,
        tickets: EventStream,
        catalog: EventStream,
        publisher: EventPublisher,
        output: TopicReader,
        reference: ReferenceFeed,
        *,
        topic: str = "sales.enriched",
        poll_timeout_s: float = 1.0,
        max_unsettled: int = 100_000,
        rejections: RejectionSink | None = None,
        clock: Callable[[], datetime] = _utcnow,
        metrics: Metrics | None = None,
        summary_every_s: float = 30.0,
    ) -> None:
        self._tickets, self._catalog, self._publisher, self._reference = (
            tickets,
            catalog,
            publisher,
            reference,
        )
        self._output = output
        self._topic, self._poll_timeout_s, self._max_unsettled = topic, poll_timeout_s, max_unsettled
        # Per line: the highest version handled and a digest of the value last published. Rebuilt at start
        # from sales.enriched itself (its headers), because the commit no longer replays every version.
        # shortcut: memory and start time grow with the topic (~400 bytes per line, measured; the read costs seconds
        # for the dev dataset); move it to a compacted state topic keyed by line when that gets too big.
        self._versions: dict[LineKey, Version] = {}
        self._published_digest: dict[LineKey, bytes] = {}
        self._unsettled: dict[LineKey, _Unsettled] = {}
        self._overflowed = False
        self._rejections, self._clock = rejections, clock
        self._rejected_here: set[str] = set()  # keys seen since the last flush: one per source message
        self._queued = 0
        self.published = 0
        self.rejected: Counter[RejectReason] = Counter()
        self.rejects_published = 0
        self.reject_publish_failures = 0
        self._metrics = metrics or NoOpMetrics()
        self._summary_every_s, self._last_summary = summary_every_s, clock()
        self._awaiting_ack: list[int] = []  # input timestamps (ms) of the first publications of this cycle
        self._last_publish: datetime | None = None
        self._caught_up: tuple[datetime, bool] | None = None
        self._pending: Counter[RejectReason] = Counter()
        self._waiting_logged = 0
        self._over_limit = 0
        self._latency_max_s = 0.0

    @property
    def waiting_for_product(self) -> int:
        return sum(
            isinstance(item.last, Rejection) and item.last.reason is RejectReason.UNKNOWN_PRODUCT
            for item in self._unsettled.values()
        )

    def start(self) -> None:
        self._restore_published()
        self._reference.load()
        self._apply_catalog()

    def _restore_published(self) -> None:
        """What sales.enriched already holds: per line, the version and value of its last message.

        Publishes nothing. A line that was never published (pending) has no state: the replay rebuilds it.
        """
        started, messages = time.monotonic(), 0
        for message in self._output.read_to_end(self._topic):
            key = _line_key(message.key) if message.key else None
            if key is None or message.value is None:
                continue
            messages += 1
            self._versions[key] = _version_of(message.headers)
            self._published_digest[key] = _digest(message.value)
        logger.info(
            "restored published lines=%d messages=%d seconds=%.1f",
            len(self._published_digest),
            messages,
            time.monotonic() - started,
        )

    def step(self) -> None:
        """One cycle. Offsets are committed after the flush, never past a line that may still change."""
        messages = self._tickets.poll(_BATCH, timeout_s=self._poll_timeout_s)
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
            self._observe_latency()
        self._flush_rejections()
        self._record_cycle(published=self.published > before)
        # Only on a change: the periodic summary and the gauges carry the steady state.
        if (waiting := self._pending[RejectReason.UNKNOWN_PRODUCT]) != self._waiting_logged:
            logger.warning("awaiting product in the catalog lines=%d", waiting)
            self._waiting_logged = waiting
        # The messages of lines that may still change stay uncommitted: a restart reads them again.
        # An untracked line (the set overflowed) holds every commit until a restart replays it.
        if not self._overflowed:
            self._tickets.commit(keep=[item.source for item in self._unsettled.values()])

    def close(self) -> None:
        self._tickets.close()
        self._catalog.close()

    def _apply_catalog(self) -> set[str]:
        """Apply every pending catalog change. Returns the SKUs it touched."""
        # The catalog group never commits, so every start replays the topic from the beginning.
        # It is polled on every cycle, even when caught up: librdkafka evicts a consumer that is not polled
        # within max.poll.interval.ms, and the source clock can stand still for longer than that.
        changed: set[str] = set()
        timeout_s = 0.0
        while True:
            messages = self._catalog.poll(timeout_s=timeout_s)
            for message in messages:
                change = parse_catalog_change(message.value or b"")
                if isinstance(change, Rejection):
                    self._reject(change, message)
                else:
                    self._reference.products.apply(change)
                    changed.add(change.sku)
            if not messages and self._catalog.caught_up():
                return changed
            timeout_s = self._poll_timeout_s

    def _process(self, messages: list[Message]) -> None:
        refs: dict[TicketLine, Message] = {}
        for message in messages:
            parsed = parse_ticket(message.value or b"")
            if isinstance(parsed, Rejection):
                self._reject(parsed, message)
                continue
            for line in parsed:
                refs[line] = message
        now = self._clock()
        for line in latest_versions(refs):
            key = (line.ticket_id, line.line_no)
            handled = self._versions.get(key)
            if handled is not None and handled > (line.version, line.exported_at):
                continue  # older than a version already handled or published, even before a restart
            # The same version is evaluated again: it may have been published with data that has changed
            # since (a restart). Publishing an identical value is skipped in _publish.
            self._versions[key] = (line.version, line.exported_at)
            self._unsettled.pop(key, None)
            item = _Unsettled(line, refs[line], now)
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
            # A line that goes from nothing (or from a rejection) to enriched is a first publication;
            # a correction caused by new reference data is not a new input-to-output latency.
            self._publish(result, first=item.last is None or isinstance(item.last, Rejection), item=item)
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

    def _publish(self, line: EnrichedLine, *, first: bool, item: _Unsettled) -> None:
        key, value = (line.ticket_id, line.line_no), encode_enriched(line)
        digest = _digest(value)
        if self._published_digest.get(key) == digest:
            return  # the topic already holds this exact value (a redelivery, or a replay after a restart)
        self._publisher.publish(self._topic, line.key, value, headers=_version_headers(item.line))
        self._published_digest[key] = digest
        self.published += 1
        self._metrics.inc(m.STREAM_ENRICHED)
        if first and item.source.timestamp_ms > 0:
            self._awaiting_ack.append(item.source.timestamp_ms)

    def _observe_latency(self) -> None:
        """The flush returned: everything published this cycle is acked, so now is the ack time."""
        acked_at = self._clock().timestamp()
        for timestamp_ms in self._awaiting_ack:
            latency = acked_at - timestamp_ms / 1000
            self._metrics.observe(m.STREAM_PUBLISH_LATENCY, latency)
            self._latency_max_s = max(self._latency_max_s, latency)
            if latency > m.PUBLISH_LIMIT_S:
                self._over_limit += 1
                self._metrics.inc(m.STREAM_PUBLISH_OVER_LIMIT)
        self._awaiting_ack.clear()

    def _record_cycle(self, *, published: bool) -> None:
        now = self._clock()
        self._pending = Counter(
            item.last.reason
            for item in self._unsettled.values()
            if isinstance(item.last, Rejection) and item.last.reason in _PENDING_REASONS
        )
        oldest = max(
            (now - item.since for item in self._unsettled.values() if isinstance(item.last, Rejection)),
            default=timedelta(0),
        )
        if published:
            self._last_publish = now
            self._metrics.set_gauge(m.STREAM_LAST_PUBLISH_TS, now.timestamp())
        self._metrics.set_gauge(m.STREAM_LAST_STEP_TS, now.timestamp())
        self._metrics.set_gauge(m.STREAM_UNSETTLED_LINES, len(self._unsettled))
        for reason in _PENDING_REASONS:
            self._metrics.set_gauge(m.STREAM_PENDING_LINES, self._pending[reason], reason=reason.value)
        self._metrics.set_gauge(m.STREAM_PENDING_OLDEST_AGE, oldest.total_seconds())
        if self._caught_up is None or (now - self._caught_up[0]).total_seconds() >= _CAUGHT_UP_EVERY_S:
            self._caught_up = (now, self._tickets.caught_up())
            self._metrics.set_gauge(m.STREAM_CAUGHT_UP, float(self._caught_up[1]))
        if self._summary_every_s > 0 and (now - self._last_summary).total_seconds() >= self._summary_every_s:
            self._log_summary(now, oldest)

    def _log_summary(self, now: datetime, oldest: timedelta) -> None:
        self._last_summary = now
        age = f"{(now - self._last_publish).total_seconds():.0f}" if self._last_publish else "never"
        logger.info(
            "summary enriched=%d rejected=%d pending=%d unsettled=%d pending_oldest_s=%.0f "
            "last_publish_age_s=%s latency_max_s=%.1f over_limit=%d reject_failures=%d caught_up=%d",
            self.published,
            sum(self.rejected.values()),
            sum(self._pending.values()),
            len(self._unsettled),
            oldest.total_seconds(),
            age,
            self._latency_max_s,
            self._over_limit,
            self.reject_publish_failures,
            self._caught_up[1] if self._caught_up else 0,
        )
        self._latency_max_s = 0.0

    def _reject(self, rejection: Rejection, source: Message) -> None:
        self.rejected[rejection.reason] += 1
        self._metrics.inc(m.STREAM_REJECTED, reason=rejection.reason.value)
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
            self._metrics.inc(m.STREAM_REJECT_PUBLISH_FAILURES)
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
        if lost:
            self._metrics.inc(m.STREAM_REJECT_PUBLISH_FAILURES, lost)
        if queued > lost:
            self._metrics.inc(m.STREAM_REJECTS_PUBLISHED, queued - lost)
