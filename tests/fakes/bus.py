"""In-memory Kafka stand-in for EventStream, EventPublisher and TopicReader. One partition per topic."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from retail.ports.events import EventPublisher, EventStream, Message, PublishError, TopicReader


class InMemoryBus(EventPublisher, TopicReader):
    def __init__(self) -> None:
        self._log: dict[str, list[Message]] = {}
        self._committed: dict[tuple[str, str], int] = {}
        self.fail_flush = False

    # EventPublisher
    def publish(
        self,
        topic: str,
        key: str,
        value: bytes,
        headers: Mapping[str, bytes] | None = None,
        timestamp_ms: int = 0,
    ) -> None:
        log = self._log.setdefault(topic, [])
        log.append(Message(topic, 0, len(log), key.encode(), value, dict(headers or {}), timestamp_ms))

    # TopicReader
    def read_to_end(self, topic: str) -> Iterable[Message]:
        return self.messages(topic)

    def flush(self, timeout_s: float = 30.0) -> None:
        if self.fail_flush:
            raise PublishError("flush failed")

    # test helpers
    def messages(self, topic: str) -> list[Message]:
        return list(self._log.get(topic, []))

    def latest_by_key(self, topic: str) -> dict[str, bytes | None]:
        return {m.key.decode(): m.value for m in self._log.get(topic, []) if m.key is not None}

    def consumer(self, topics: Sequence[str], group: str) -> InMemoryConsumer:
        return InMemoryConsumer(self, list(topics), group)


class InMemoryConsumer(EventStream):
    def __init__(self, bus: InMemoryBus, topics: list[str], group: str) -> None:
        self._bus, self._topics, self._group = bus, topics, group
        self._pos = {t: bus._committed.get((group, t), 0) for t in topics}

    def poll(self, max_messages: int = 500, timeout_s: float = 1.0) -> list[Message]:
        out: list[Message] = []
        for topic in self._topics:
            log = self._bus._log.get(topic, [])
            take = log[self._pos[topic] : self._pos[topic] + (max_messages - len(out))]
            self._pos[topic] += len(take)
            out.extend(take)
        return out

    def commit(self, keep: Iterable[Message] = ()) -> None:
        floor = dict(self._pos)
        for message in keep:
            floor[message.topic] = min(floor[message.topic], message.offset)
        for topic, pos in floor.items():
            self._bus._committed[(self._group, topic)] = pos

    def caught_up(self) -> bool:
        return all(self._pos[t] >= len(self._bus._log.get(t, [])) for t in self._topics)

    def close(self) -> None:
        pass
