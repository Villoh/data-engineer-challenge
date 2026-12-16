"""The rejected-topic adapter and the topic bootstrap, against hand-made stand-ins of the Kafka client."""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, field

import pytest
from confluent_kafka import KafkaError, KafkaException

from retail.config import KafkaSettings
from retail.infrastructure.kafka import (
    KafkaRejectionSink,
    TopicError,
    ensure_topic,
    rejection_producer_config,
)
from retail.ports.events import PublishError

SETTINGS = KafkaSettings(bootstrap_servers="broker:9092", group_prefix="stream-")
TOPIC = "sales.rejected"


@dataclass
class FakeProducer:
    produced: list[tuple[str, bytes, bytes]] = field(default_factory=list)
    callbacks: list = field(default_factory=list)
    delivery_error: KafkaError | None = None
    undelivered_after_flush: int = 0
    full_queue_failures: int = 0
    polls: list[float] = field(default_factory=list)
    flush_timeouts: list[float] = field(default_factory=list)

    def produce(self, topic, key, value, on_delivery):
        if self.full_queue_failures:
            self.full_queue_failures -= 1
            raise BufferError("queue full")
        self.produced.append((topic, key, value))
        self.callbacks.append(on_delivery)

    def poll(self, timeout):
        self.polls.append(timeout)
        return 0

    def flush(self, timeout):
        self.flush_timeouts.append(timeout)
        callbacks, self.callbacks = self.callbacks, []
        for callback in callbacks:
            callback(self.delivery_error, object())
        return self.undelivered_after_flush


# --- KafkaRejectionSink ---


def test_publish_writes_to_its_own_topic_with_the_key_as_utf8_and_the_value_untouched():
    producer = FakeProducer()
    KafkaRejectionSink(producer, TOPIC).publish("pos-a.tickets/0/7", b'{"reason":"X"}')
    assert producer.produced == [(TOPIC, b"pos-a.tickets/0/7", b'{"reason":"X"}')]


def test_flush_reports_zero_when_everything_was_delivered():
    sink = KafkaRejectionSink(FakeProducer(), TOPIC)
    sink.publish("k", b"v")
    assert sink.flush() == 0


def test_flush_reports_the_failed_deliveries_without_raising_and_the_next_flush_starts_clean():
    producer = FakeProducer(delivery_error=KafkaError(KafkaError._MSG_TIMED_OUT))
    sink = KafkaRejectionSink(producer, TOPIC)
    sink.publish("a", b"1")
    sink.publish("b", b"2")

    assert sink.flush() == 2

    producer.delivery_error = None
    sink.publish("c", b"3")
    assert sink.flush() == 0


def test_flush_reports_the_messages_still_in_flight_after_the_timeout():
    sink = KafkaRejectionSink(FakeProducer(undelivered_after_flush=3), TOPIC)
    sink.publish("k", b"v")
    assert sink.flush(timeout_s=1.0) == 3


def test_flush_waits_only_the_time_it_is_given():
    producer = FakeProducer()
    KafkaRejectionSink(producer, TOPIC).flush(timeout_s=2.5)
    assert producer.flush_timeouts == [2.5]


def test_publish_waits_for_room_when_the_local_queue_is_full():
    producer = FakeProducer(full_queue_failures=1)
    KafkaRejectionSink(producer, TOPIC).publish("k", b"v")
    assert producer.polls and len(producer.produced) == 1


def test_publish_raises_when_the_local_queue_stays_full():
    with pytest.raises(PublishError):
        KafkaRejectionSink(FakeProducer(full_queue_failures=2), TOPIC).publish("k", b"v")


def test_the_producer_is_idempotent_and_gives_up_on_a_message_quickly():
    config = rejection_producer_config(SETTINGS)
    assert config["bootstrap.servers"] == "broker:9092"
    assert config["enable.idempotence"] is True
    # A dead topic must cost seconds, not the 5 minutes of the default, so it never stalls the stream.
    assert config["message.timeout.ms"] <= 30_000


# --- ensure_topic ---


class FakeAdmin:
    def __init__(self, error: KafkaError | None = None) -> None:
        self.created: list[tuple[str, int, int]] = []
        self._error = error

    def create_topics(self, topics, request_timeout=None):
        futures = {}
        for topic in topics:
            self.created.append((topic.topic, topic.num_partitions, topic.replication_factor))
            future: Future = Future()
            if self._error is None:
                future.set_result(None)
            else:
                future.set_exception(KafkaException(self._error))
            futures[topic.topic] = future
        return futures


def test_ensure_topic_creates_the_topic():
    admin = FakeAdmin()
    ensure_topic(SETTINGS, TOPIC, admin=admin)
    assert [name for name, *_ in admin.created] == [TOPIC]


def test_ensure_topic_is_idempotent_when_the_topic_already_exists():
    ensure_topic(SETTINGS, TOPIC, admin=FakeAdmin(KafkaError(KafkaError.TOPIC_ALREADY_EXISTS)))


def test_ensure_topic_names_the_topic_when_it_cannot_be_created():
    admin = FakeAdmin(KafkaError(KafkaError.TOPIC_AUTHORIZATION_FAILED))
    with pytest.raises(TopicError, match=TOPIC):
        ensure_topic(SETTINGS, TOPIC, admin=admin)
