"""In-memory stand-in of the rejected-messages topic, with switches to simulate a broken topic."""

from __future__ import annotations

import json

from retail.ports.events import PublishError
from retail.ports.rejections import RejectionSink


class InMemoryRejectionSink(RejectionSink):
    def __init__(self) -> None:
        self.records: list[tuple[str, bytes]] = []
        self.fail_publish = False
        self.undelivered = 0  # what the next flush reports as not delivered
        self.flushes = 0

    def publish(self, key: str, value: bytes) -> None:
        if self.fail_publish:
            raise PublishError("the rejected topic is unavailable")
        self.records.append((key, value))

    def flush(self, timeout_s: float = 5.0) -> int:
        self.flushes += 1
        lost, self.undelivered = self.undelivered, 0
        return lost

    def documents(self) -> list[tuple[str, dict]]:
        return [(key, json.loads(value)) for key, value in self.records]
