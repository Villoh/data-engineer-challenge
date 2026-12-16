"""Kafka adapters against a hand-made stand-in of the confluent_kafka client (no broker needed)."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from confluent_kafka import KafkaError, KafkaException, TopicPartition

from retail.config import KafkaSettings
from retail.infrastructure.kafka import (
    KafkaEventPublisher,
    KafkaEventStream,
    consumer_config,
    producer_config,
)
from retail.ports.events import Message, PublishError

SETTINGS = KafkaSettings(bootstrap_servers="broker:9092", group_prefix="stream-")
INVALID_OFFSET = -1001  # librdkafka OFFSET_INVALID: nothing fetched yet


@dataclass
class FakeKafkaMessage:
    topic_name: str = "t"
    partition_no: int = 0
    offset_no: int = 0
    key_bytes: bytes | None = b"k"
    value_bytes: bytes | None = b"v"
    header_list: list[tuple[str, bytes | None]] | None = None
    ts_ms: int = 1_700_000_000_000
    err: KafkaError | None = None

    def topic(self):
        return self.topic_name

    def partition(self):
        return self.partition_no

    def offset(self):
        return self.offset_no

    def key(self):
        return self.key_bytes

    def value(self):
        return self.value_bytes

    def headers(self):
        return self.header_list

    def timestamp(self):
        return (1, self.ts_ms)

    def error(self):
        return self.err


@dataclass
class FakeConsumer:
    batch: list[FakeKafkaMessage] = field(default_factory=list)
    assigned: list[TopicPartition] = field(default_factory=list)
    positions: dict[tuple[str, int], int] = field(default_factory=dict)
    watermarks: dict[tuple[str, int], tuple[int, int]] = field(default_factory=dict)
    committed_offsets: dict[tuple[str, int], int] = field(default_factory=dict)
    subscribed: list[str] = field(default_factory=list)
    consume_args: tuple[int, float] | None = None
    commits: list[tuple[list[tuple[str, int, int]], bool]] = field(default_factory=list)
    closed: bool = False

    def subscribe(self, topics):
        self.subscribed = list(topics)

    def consume(self, num_messages, timeout):
        self.consume_args = (num_messages, timeout)
        out, self.batch = self.batch, []
        return out

    def commit(self, offsets, asynchronous):
        self.commits.append(([(tp.topic, tp.partition, tp.offset) for tp in offsets], asynchronous))

    def assignment(self):
        return self.assigned

    def position(self, partitions):
        return [
            TopicPartition(tp.topic, tp.partition, self.positions[(tp.topic, tp.partition)])
            for tp in partitions
        ]

    def committed(self, partitions, timeout=None):
        def offset(tp):
            return self.committed_offsets.get((tp.topic, tp.partition), INVALID_OFFSET)

        return [TopicPartition(tp.topic, tp.partition, offset(tp)) for tp in partitions]

    def get_watermark_offsets(self, partition, timeout=None, cached=False):
        return self.watermarks[(partition.topic, partition.partition)]

    def close(self):
        self.closed = True


def stream(consumer: FakeConsumer, topics=("t",)) -> KafkaEventStream:
    return KafkaEventStream(consumer, list(topics))


# --- EventStream -----------------------------------------------------------------------------------


def test_stream_subscribes_to_its_topics():
    consumer = FakeConsumer()
    stream(consumer, ["a", "b"])
    assert consumer.subscribed == ["a", "b"]


def test_poll_converts_kafka_messages_and_forwards_the_limits():
    consumer = FakeConsumer(
        batch=[
            FakeKafkaMessage("t", 1, 7, b"key", b"value", [("schema-version", b"3"), ("empty", None)], 42),
            FakeKafkaMessage("t", 0, 0, None, None, None, 43),
        ]
    )

    messages = stream(consumer).poll(max_messages=10, timeout_s=0.5)

    assert consumer.consume_args == (10, 0.5)
    assert messages == [
        Message("t", 1, 7, b"key", b"value", {"schema-version": b"3", "empty": b""}, 42),
        Message("t", 0, 0, None, None, {}, 43),
    ]


def test_poll_without_messages_returns_an_empty_list():
    assert stream(FakeConsumer()).poll() == []


def test_poll_raises_when_the_broker_reports_an_error():
    broken = FakeKafkaMessage(err=KafkaError(KafkaError._TRANSPORT))
    with pytest.raises(KafkaException):
        stream(FakeConsumer(batch=[broken])).poll()


def test_commit_is_synchronous_and_commits_the_next_offset_of_each_partition():
    consumer = FakeConsumer(
        batch=[
            FakeKafkaMessage("t", 0, 4),
            FakeKafkaMessage("t", 0, 5),
            FakeKafkaMessage("t", 1, 9),
            FakeKafkaMessage("u", 0, 0),
        ]
    )
    s = stream(consumer, ["t", "u"])
    s.poll()

    s.commit()

    [(offsets, asynchronous)] = consumer.commits
    assert asynchronous is False
    assert sorted(offsets) == [("t", 0, 6), ("t", 1, 10), ("u", 0, 1)]


def test_commit_before_any_message_commits_nothing():
    consumer = FakeConsumer()
    s = stream(consumer)
    s.commit()
    assert consumer.commits == []


def test_commit_remembers_positions_between_commits():
    consumer = FakeConsumer(batch=[FakeKafkaMessage("t", 0, 0)])
    s = stream(consumer)
    s.poll()
    s.commit()
    consumer.batch = [FakeKafkaMessage("t", 0, 1)]
    s.poll()
    s.commit()
    assert [offsets for offsets, _ in consumer.commits] == [[("t", 0, 1)], [("t", 0, 2)]]


def test_caught_up_is_false_while_no_partition_is_assigned():
    assert not stream(FakeConsumer()).caught_up()


def test_caught_up_compares_the_position_with_the_high_watermark_of_every_partition():
    consumer = FakeConsumer(
        assigned=[TopicPartition("t", 0), TopicPartition("t", 1)],
        positions={("t", 0): 5, ("t", 1): 3},
        watermarks={("t", 0): (0, 5), ("t", 1): (0, 4)},
    )
    s = stream(consumer)
    assert not s.caught_up()

    consumer.positions[("t", 1)] = 4
    assert s.caught_up()


def test_caught_up_treats_an_unfetched_position_as_the_start_of_the_partition():
    consumer = FakeConsumer(
        assigned=[TopicPartition("t", 0), TopicPartition("e", 0)],
        positions={("t", 0): INVALID_OFFSET, ("e", 0): INVALID_OFFSET},
        watermarks={("t", 0): (0, 3), ("e", 0): (8, 8)},
    )
    assert not stream(consumer).caught_up()  # "t" has messages that were never fetched

    consumer.watermarks[("t", 0)] = (0, 0)
    assert stream(consumer).caught_up()  # both partitions are empty


def test_caught_up_uses_the_committed_offset_when_the_position_is_unfetched():
    # A group that committed up to the end fetches nothing, so its position stays invalid forever.
    consumer = FakeConsumer(
        assigned=[TopicPartition("t", 0)],
        positions={("t", 0): INVALID_OFFSET},
        watermarks={("t", 0): (0, 5)},
        committed_offsets={("t", 0): 5},
    )
    s = stream(consumer)
    assert s.caught_up()

    consumer.committed_offsets[("t", 0)] = 4
    assert not s.caught_up()


def test_close_closes_the_consumer():
    consumer = FakeConsumer()
    stream(consumer).close()
    assert consumer.closed


def test_consumer_config_prefixes_the_group_and_commits_manually_from_the_earliest_offset():
    config = consumer_config(SETTINGS, "enrichment")
    assert config["bootstrap.servers"] == "broker:9092"
    assert config["group.id"] == "stream-enrichment"
    assert config["enable.auto.commit"] is False
    assert config["auto.offset.reset"] == "earliest"


# --- EventPublisher --------------------------------------------------------------------------------


@dataclass
class FakeProducer:
    produced: list[tuple[str, bytes, bytes]] = field(default_factory=list)
    callbacks: list = field(default_factory=list)
    delivery_error: KafkaError | None = None
    undelivered_after_flush: int = 0
    full_queue_failures: int = 0
    polls: list[float] = field(default_factory=list)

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
        callbacks, self.callbacks = self.callbacks, []
        for callback in callbacks:
            callback(self.delivery_error, object())
        return self.undelivered_after_flush


def test_publish_sends_the_key_as_utf8_and_the_value_untouched():
    producer = FakeProducer()
    KafkaEventPublisher(producer).publish("sales.enriched", "T-1-1", b'{"a":1}')
    assert producer.produced == [("sales.enriched", b"T-1-1", b'{"a":1}')]


def test_flush_returns_when_every_message_was_delivered():
    publisher = KafkaEventPublisher(FakeProducer())
    publisher.publish("t", "k", b"v")
    publisher.flush()


def test_flush_raises_when_a_delivery_failed_and_the_next_flush_starts_clean():
    producer = FakeProducer(delivery_error=KafkaError(KafkaError._MSG_TIMED_OUT))
    publisher = KafkaEventPublisher(producer)
    publisher.publish("t", "k", b"v")

    with pytest.raises(PublishError):
        publisher.flush()

    producer.delivery_error = None
    publisher.publish("t", "k", b"v")
    publisher.flush()


def test_flush_raises_when_messages_are_still_in_flight_after_the_timeout():
    publisher = KafkaEventPublisher(FakeProducer(undelivered_after_flush=2))
    publisher.publish("t", "k", b"v")
    with pytest.raises(PublishError, match="2"):
        publisher.flush(timeout_s=1.0)


def test_publish_waits_for_room_when_the_local_queue_is_full():
    producer = FakeProducer(full_queue_failures=1)
    KafkaEventPublisher(producer).publish("t", "k", b"v")
    assert producer.polls and len(producer.produced) == 1


def test_publish_raises_when_the_local_queue_stays_full():
    publisher = KafkaEventPublisher(FakeProducer(full_queue_failures=2))
    with pytest.raises(PublishError):
        publisher.publish("t", "k", b"v")


def test_producer_config_is_idempotent():
    config = producer_config(SETTINGS)
    assert config["bootstrap.servers"] == "broker:9092"
    assert config["enable.idempotence"] is True
