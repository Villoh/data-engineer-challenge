"""Ports: Kafka-like event streams. Consume with commit-after-processing (at-least-once)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Message:
    topic: str
    partition: int
    offset: int
    key: bytes | None
    value: bytes | None
    headers: Mapping[str, bytes] = field(default_factory=dict)
    timestamp_ms: int = 0


class PublishError(Exception):
    pass


class EventStream(ABC):
    """A consumer-group subscription. Topics and group are fixed when the adapter is built."""

    @abstractmethod
    def poll(self, max_messages: int = 500, timeout_s: float = 1.0) -> list[Message]:
        """Next messages, possibly none after the timeout."""
        ...

    @abstractmethod
    def commit(self, keep: Iterable[Message] = ()) -> None:
        """Commit the position of everything returned by poll so far, but never past a message in `keep`.

        Those messages are still needed (an unsettled or pending line), so a restart must read them again."""
        ...

    @abstractmethod
    def caught_up(self) -> bool:
        """True when the position has reached the end offsets of every assigned partition."""
        ...

    @abstractmethod
    def close(self) -> None: ...


class EventPublisher(ABC):
    @abstractmethod
    def publish(
        self, topic: str, key: str, value: bytes, headers: Mapping[str, bytes] | None = None
    ) -> None: ...

    @abstractmethod
    def flush(self, timeout_s: float = 30.0) -> None:
        """Wait for delivery. Raises PublishError if anything was not delivered."""
        ...


class TopicReader(ABC):
    """Reads a whole topic outside any consumer group: nothing is assigned by a group or committed."""

    @abstractmethod
    def read_to_end(self, topic: str) -> Iterable[Message]:
        """Every message of `topic` from the beginning up to the end offsets taken when the call starts,
        in offset order within each partition. Nothing if the topic does not exist."""
        ...
