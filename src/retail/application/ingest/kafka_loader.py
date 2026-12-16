"""Bronze load of pos-a.tickets and catalog.products.

Read until the stream is caught up, store each batch, and only then commit it: a crash in between re-reads
the batch, and insert_new skips what is already there (at-least-once reading, exactly-once rows).
Messages the domain parser rejects are stored anyway, because silver decides; they also get a REJECTS row.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from retail.domain.models import Rejection
from retail.domain.pii import redact_pii
from retail.domain.products import parse_catalog_change
from retail.domain.tickets import parse_ticket
from retail.ports.events import EventStream, Message
from retail.ports.warehouse import WarehouseWriter

log = logging.getLogger(__name__)

# topic -> (bronze table, parser whose Rejection becomes a REJECTS row)
TOPICS: dict[str, tuple[str, Callable[[bytes], Any]]] = {
    "pos-a.tickets": ("POS_A_MESSAGES", parse_ticket),
    "catalog.products": ("CATALOG_MESSAGES", parse_catalog_change),
}
MESSAGE_KEY = ("KAFKA_TOPIC", "KAFKA_PARTITION", "KAFKA_OFFSET")


def load_kafka_messages(stream: EventStream, warehouse: WarehouseWriter, *, batch_size: int = 10_000) -> int:
    """Returns the message rows inserted (REJECTS rows are not counted)."""
    inserted = 0
    while True:
        batch = stream.poll(batch_size)
        if batch:
            inserted += _store(batch, warehouse)
            stream.commit()
        if stream.caught_up():
            return inserted


def _store(batch: list[Message], warehouse: WarehouseWriter) -> int:
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    rejects: list[dict[str, Any]] = []
    for message in batch:
        table, parse = TOPICS[message.topic]
        value = message.value if message.value is not None else b""
        rows[table].append(_message_row(message, value))
        if isinstance(rejection := parse(value), Rejection):
            rejects.append(_reject_row(message, rejection))

    inserted = sum(warehouse.insert_new(table, table_rows, MESSAGE_KEY) for table, table_rows in rows.items())
    if rejects:
        warehouse.insert_new("REJECTS", rejects, ("SOURCE", "REF"))
    log.info("kafka batch messages=%d inserted=%d rejected=%d", len(batch), inserted, len(rejects))
    return inserted


def _message_row(message: Message, value: bytes) -> dict[str, Any]:
    schema_version = message.headers.get("schema-version")
    return {
        "KAFKA_TOPIC": message.topic,
        "KAFKA_PARTITION": message.partition,
        "KAFKA_OFFSET": message.offset,
        "KAFKA_KEY": message.key.decode(errors="replace") if message.key is not None else None,
        "KAFKA_TIMESTAMP_MS": message.timestamp_ms,
        "SCHEMA_VERSION": schema_version.decode() if schema_version is not None else None,
        "RAW_VALUE": redact_pii(value.decode(errors="replace")),
    }


def _reject_row(message: Message, rejection: Rejection) -> dict[str, Any]:
    return {
        "SOURCE": message.topic,
        "REF": f"{message.topic}:{message.partition}:{message.offset}",
        "REASON": rejection.reason.value,
        "DETAIL": rejection.detail,
        "REJECTED_AT": datetime.now(UTC),
    }
