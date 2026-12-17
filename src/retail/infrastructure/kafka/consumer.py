"""EventStream over a confluent_kafka consumer (manual commits, at-least-once), and TopicReader."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from confluent_kafka import OFFSET_BEGINNING, Consumer, KafkaException, TopicPartition

from retail.config import KafkaSettings
from retail.ports.events import EventStream, Message, TopicReader

_BROKER_TIMEOUT_S = 10.0


def consumer_config(settings: KafkaSettings, group: str) -> dict[str, Any]:
    return {
        "bootstrap.servers": settings.bootstrap_servers,
        "group.id": settings.group_prefix + group,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
        # An uncached watermark query (caught_up) waits for the fetch in flight on the same connection:
        # with the default 500 ms long poll every cycle paid ~0.45 s per partition.
        "fetch.wait.max.ms": 100,
        # After a kill -9 the dead member keeps its partitions until its session expires (45 s by default),
        # too close to the 60 s publication limit. 10 s is above group.min.session.timeout.ms (6 s by
        # default in Kafka and Redpanda) and leaves three heartbeats per session.
        "session.timeout.ms": 10_000,
        "heartbeat.interval.ms": 3_000,
    }


class KafkaEventStream(EventStream):
    def __init__(self, consumer: Any, topics: Sequence[str]) -> None:
        self._consumer = consumer
        self._consumer.subscribe(list(topics))
        self._positions: dict[tuple[str, int], int] = {}  # (topic, partition) -> next offset to read
        self._committed: dict[tuple[str, int], int] = {}

    def poll(self, max_messages: int = 500, timeout_s: float = 1.0) -> list[Message]:
        messages = []
        for raw in self._consumer.consume(max_messages, timeout_s):
            messages.append(_message(raw))
            self._positions[(raw.topic(), raw.partition())] = raw.offset() + 1
        return messages

    def commit(self, keep: Iterable[Message] = ()) -> None:
        offsets = dict(self._positions)
        for message in keep:
            partition = (message.topic, message.partition)
            offsets[partition] = min(offsets.get(partition, message.offset), message.offset)
        changed = {p: o for p, o in offsets.items() if self._committed.get(p) != o}
        if not changed:
            return
        self._consumer.commit(
            offsets=[TopicPartition(topic, partition, o) for (topic, partition), o in changed.items()],
            asynchronous=False,
        )
        self._committed.update(changed)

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


def _message(raw: Any) -> Message:
    if raw.error() is not None:
        raise KafkaException(raw.error())
    headers = {name: value or b"" for name, value in raw.headers() or []}
    return Message(
        raw.topic(), raw.partition(), raw.offset(), raw.key(), raw.value(), headers, raw.timestamp()[1]
    )


class KafkaTopicReader(TopicReader):
    """Reads partitions by assignment: no group membership and no commit."""

    def __init__(self, consumer: Any) -> None:
        self._consumer = consumer

    def read_to_end(self, topic: str) -> Iterator[Message]:
        metadata = self._consumer.list_topics(topic, timeout=_BROKER_TIMEOUT_S).topics.get(topic)
        if metadata is None or metadata.error is not None:  # the topic does not exist (yet)
            return
        ends: dict[int, int] = {}
        for partition in metadata.partitions:
            low, high = self._consumer.get_watermark_offsets(
                TopicPartition(topic, partition), timeout=_BROKER_TIMEOUT_S
            )
            if high > low:
                ends[partition] = high
        self._consumer.assign([TopicPartition(topic, p, OFFSET_BEGINNING) for p in ends])
        try:
            while ends:
                batch = self._consumer.consume(10_000, 1.0)
                for raw in batch:
                    message = _message(raw)
                    if message.offset < ends.get(message.partition, 0):
                        yield message
                    if message.offset + 1 >= ends.get(message.partition, 0):
                        ends.pop(message.partition, None)
                if not batch:  # offsets may have gaps (compaction, transaction markers): ask the position
                    assigned = [TopicPartition(topic, p) for p in ends]
                    for position in self._consumer.position(assigned):
                        if position.offset >= ends[position.partition]:
                            ends.pop(position.partition)
        finally:
            self._consumer.unassign()


def kafka_stream(settings: KafkaSettings, topics: Sequence[str], group: str) -> KafkaEventStream:
    return KafkaEventStream(Consumer(consumer_config(settings, group)), topics)


def kafka_topic_reader(settings: KafkaSettings) -> KafkaTopicReader:
    # A group id is required by the client; with assign() it never joins the group nor commits.
    return KafkaTopicReader(Consumer(consumer_config(settings, "enrichment-restore")))
