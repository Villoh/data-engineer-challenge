"""RejectionSink over its own producer, and the creation of the rejected topic."""

from __future__ import annotations

from typing import Any

from confluent_kafka import KafkaError, KafkaException, Producer
from confluent_kafka.admin import AdminClient, NewTopic

from retail.config import KafkaSettings
from retail.ports.events import PublishError
from retail.ports.rejections import RejectionSink

_QUEUE_FULL_WAIT_S = 1.0
# A dead topic must cost seconds, not the 5 minutes librdkafka waits by default.
_MESSAGE_TIMEOUT_MS = 20_000


class TopicError(Exception):
    pass


def rejection_producer_config(settings: KafkaSettings) -> dict[str, Any]:
    return {
        "bootstrap.servers": settings.bootstrap_servers,
        "enable.idempotence": True,
        "message.timeout.ms": _MESSAGE_TIMEOUT_MS,
    }


class KafkaRejectionSink(RejectionSink):
    def __init__(self, producer: Any, topic: str) -> None:
        self._producer, self._topic = producer, topic
        self._failures = 0

    def publish(self, key: str, value: bytes) -> None:
        try:
            self._produce(key, value)
        except BufferError:
            self._producer.poll(_QUEUE_FULL_WAIT_S)  # serves delivery reports, which frees queue slots
            try:
                self._produce(key, value)
            except BufferError as error:
                raise PublishError("producer queue is full") from error

    def flush(self, timeout_s: float = 5.0) -> int:
        in_flight = self._producer.flush(timeout_s)
        failed, self._failures = self._failures, 0
        return failed + in_flight

    def _produce(self, key: str, value: bytes) -> None:
        self._producer.produce(self._topic, key=key.encode(), value=value, on_delivery=self._on_delivery)

    def _on_delivery(self, error: KafkaError | None, _message: Any) -> None:
        if error is not None:
            self._failures += 1


def kafka_rejection_sink(settings: KafkaSettings) -> KafkaRejectionSink:
    return KafkaRejectionSink(Producer(rejection_producer_config(settings)), settings.rejected_topic)


def ensure_topic(
    settings: KafkaSettings, topic: str, *, admin: Any = None, partitions: int = 1, timeout_s: float = 10.0
) -> None:
    """Create the topic if it is missing. Same retention as the kit's topics: nothing expires, so a
    rejection stays available as evidence. One partition: low volume and the key is a position, so no
    ordering is needed. shortcut: replication factor 1 (single broker), raise it on a real cluster."""
    admin = admin or AdminClient({"bootstrap.servers": settings.bootstrap_servers})
    new_topic = NewTopic(
        topic,
        num_partitions=partitions,
        replication_factor=1,
        config={"retention.ms": "-1", "cleanup.policy": "delete"},
    )
    try:
        for future in admin.create_topics([new_topic], request_timeout=timeout_s).values():
            future.result(timeout=timeout_s)
    except KafkaException as error:
        if error.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
            raise TopicError(f"could not create topic {topic}: {error}") from error
