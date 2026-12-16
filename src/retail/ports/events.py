"""Ports: Kafka-like event streams. Consume with commit-after-processing (at-least-once)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol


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


class EventStream(Protocol):
    """A consumer-group subscription. Topics and group are fixed when the adapter is built."""

    def poll(self, max_messages: int = 500, timeout_s: float = 1.0) -> list[Message]:
        """Next messages, possibly none after the timeout."""
        ...

    def commit(self) -> None:
        """Commit the position of everything returned by poll so far."""
        ...

    def caught_up(self) -> bool:
        """True when the position has reached the end offsets of every assigned partition."""
        ...

    def close(self) -> None: ...


class EventPublisher(Protocol):
    def publish(self, topic: str, key: str, value: bytes) -> None: ...

    def flush(self, timeout_s: float = 30.0) -> None:
        """Wait for delivery. Raises PublishError if anything was not delivered."""
        ...
