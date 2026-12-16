"""Port: where the stream publishes its final rejections (the sales.rejected topic)."""

from __future__ import annotations

from abc import ABC, abstractmethod


class RejectionSink(ABC):
    """The topic is fixed when the adapter is built. Delivery problems are reported, never fatal."""

    @abstractmethod
    def publish(self, key: str, value: bytes) -> None:
        """Queue one message. Raises PublishError when it cannot even be queued."""
        ...

    @abstractmethod
    def flush(self, timeout_s: float = 5.0) -> int:
        """Wait for delivery. Returns how many messages were not delivered; does not raise for that."""
        ...
