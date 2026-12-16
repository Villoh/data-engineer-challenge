"""EventStream over a confluent_kafka consumer: manual commits, at-least-once."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from confluent_kafka import Consumer, KafkaException, TopicPartition

from retail.config import KafkaSettings
from retail.ports.events import EventStream, Message

_BROKER_TIMEOUT_S = 10.0


def consumer_config(settings: KafkaSettings, group: str) -> dict[str, Any]:
    return {
        "bootstrap.servers": settings.bootstrap_servers,
        "group.id": settings.group_prefix + group,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    }


class KafkaEventStream(EventStream):
    def __init__(self, consumer: Any, topics: Sequence[str]) -> None:
        self._consumer = consumer
        self._consumer.subscribe(list(topics))
        self._uncommitted: dict[tuple[str, int], int] = {}  # (topic, partition) -> next offset to read

    def poll(self, max_messages: int = 500, timeout_s: float = 1.0) -> list[Message]:
        messages = []
        for raw in self._consumer.consume(max_messages, timeout_s):
            if raw.error() is not None:
                raise KafkaException(raw.error())
            self._uncommitted[(raw.topic(), raw.partition())] = raw.offset() + 1
            headers = {name: value or b"" for name, value in raw.headers() or []}
            messages.append(
                Message(
                    raw.topic(),
                    raw.partition(),
                    raw.offset(),
                    raw.key(),
                    raw.value(),
                    headers,
                    raw.timestamp()[1],
                )
            )
        return messages

    def commit(self) -> None:
        if not self._uncommitted:
            return
        offsets = [
            TopicPartition(topic, partition, offset)
            for (topic, partition), offset in self._uncommitted.items()
        ]
        self._consumer.commit(offsets=offsets, asynchronous=False)
        self._uncommitted.clear()

    def caught_up(self) -> bool:
        assigned = self._consumer.assignment()
        if not assigned:  # the group rebalance has not finished yet
            return False
        for partition, position in zip(assigned, self._consumer.position(assigned), strict=True):
            low, high = self._consumer.get_watermark_offsets(partition, timeout=_BROKER_TIMEOUT_S)
            if max(self._next_offset(position), low) < high:
                return False
        return True

    def _next_offset(self, position: TopicPartition) -> int:
        """The position, or the committed offset when nothing was fetched.

        A group that committed up to the end fetches nothing, so its position stays invalid.
        Negative means unknown: the caller falls back to the low watermark.
        """
        if position.offset >= 0:
            return position.offset
        return self._consumer.committed([position], timeout=_BROKER_TIMEOUT_S)[0].offset

    def close(self) -> None:
        self._consumer.close()


def kafka_stream(settings: KafkaSettings, topics: Sequence[str], group: str) -> KafkaEventStream:
    return KafkaEventStream(Consumer(consumer_config(settings, group)), topics)
