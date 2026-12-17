"""EventPublisher over an idempotent confluent_kafka producer."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from confluent_kafka import KafkaError, Producer

from retail.config import KafkaSettings
from retail.ports.events import EventPublisher, PublishError

_QUEUE_FULL_WAIT_S = 1.0


def producer_config(settings: KafkaSettings) -> dict[str, Any]:
    return {"bootstrap.servers": settings.bootstrap_servers, "enable.idempotence": True}


class KafkaEventPublisher(EventPublisher):
    def __init__(self, producer: Any) -> None:
        self._producer = producer
        self._failures: list[KafkaError] = []

    def publish(self, topic: str, key: str, value: bytes, headers: Mapping[str, bytes] | None = None) -> None:
        try:
            self._produce(topic, key, value, headers)
        except BufferError:
            self._producer.poll(_QUEUE_FULL_WAIT_S)  # serves delivery reports, which frees queue slots
            try:
                self._produce(topic, key, value, headers)
            except BufferError as error:
                raise PublishError("producer queue is full") from error

    def flush(self, timeout_s: float = 30.0) -> None:
        in_flight = self._producer.flush(timeout_s)
        failures, self._failures = self._failures, []
        if failures:
            raise PublishError(f"{len(failures)} messages were not delivered, first error: {failures[0]}")
        if in_flight:
            raise PublishError(f"{in_flight} messages still in flight after {timeout_s}s")

    def _produce(self, topic: str, key: str, value: bytes, headers: Mapping[str, bytes] | None) -> None:
        self._producer.produce(
            topic,
            key=key.encode(),
            value=value,
            on_delivery=self._on_delivery,
            headers=dict(headers) if headers else None,
        )

    def _on_delivery(self, error: KafkaError | None, _message: Any) -> None:
        if error is not None:
            self._failures.append(error)


def kafka_publisher(settings: KafkaSettings) -> KafkaEventPublisher:
    return KafkaEventPublisher(Producer(producer_config(settings)))
