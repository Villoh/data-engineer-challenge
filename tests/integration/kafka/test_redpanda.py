"""Publish -> consume -> commit -> resume, against a throwaway Redpanda container.

Never uses the kit's source system or Kafka: its clock is global. Run with `pytest -m kafka`.
"""

from __future__ import annotations

import socket
import subprocess
import time
import uuid
from collections.abc import Iterator

import pytest
from confluent_kafka.admin import AdminClient, NewTopic

from retail.config import KafkaSettings
from retail.infrastructure.kafka import check_broker, kafka_publisher, kafka_stream
from retail.ports.events import EventStream, Message

pytestmark = pytest.mark.kafka

IMAGE = "redpandadata/redpanda:v24.2.27"
PARTITIONS = 2
MESSAGES = 5


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=False)


@pytest.fixture(scope="module")
def settings() -> Iterator[KafkaSettings]:
    if _docker("version").returncode != 0:
        pytest.skip("docker is not available")
    port = _free_port()
    name = f"retail-it-redpanda-{uuid.uuid4().hex[:8]}"
    started = _docker(
        *("run", "-d", "--rm", "--name", name, "-p", f"127.0.0.1:{port}:{port}", IMAGE),
        *("redpanda", "start", "--mode=dev-container", "--smp=1", "--memory=1G"),
        f"--kafka-addr=0.0.0.0:{port}",
        f"--advertise-kafka-addr=localhost:{port}",
    )
    assert started.returncode == 0, started.stderr
    try:
        bootstrap = f"localhost:{port}"
        admin = AdminClient({"bootstrap.servers": bootstrap})
        _wait_until_ready(admin)
        yield KafkaSettings(bootstrap_servers=bootstrap, group_prefix=f"it-{uuid.uuid4().hex[:8]}-")
    finally:
        _docker("rm", "-f", name)


@pytest.fixture
def topic(settings: KafkaSettings) -> str:
    """A fresh topic holding v0..v4, so tests do not share offsets."""
    name = f"it.sales.{uuid.uuid4().hex[:8]}"
    admin = AdminClient({"bootstrap.servers": settings.bootstrap_servers})
    for future in admin.create_topics([NewTopic(name, num_partitions=PARTITIONS)]).values():
        future.result(timeout=30)
    publisher = kafka_publisher(settings)
    for i in range(MESSAGES):
        publisher.publish(name, f"key-{i}", f"v{i}".encode())
    publisher.flush()
    return name


def _wait_until_ready(admin: AdminClient, timeout_s: float = 90.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            admin.list_topics(timeout=2)
            return
        except Exception:  # the broker is still booting, any client error means "not yet"
            time.sleep(1)
    pytest.fail("Redpanda did not become ready")


def _read(stream: EventStream, count: int, timeout_s: float = 30.0) -> list[Message]:
    """Poll until `count` messages arrived (the first polls wait for the group rebalance)."""
    got: list[Message] = []
    deadline = time.monotonic() + timeout_s
    while len(got) < count and time.monotonic() < deadline:
        got += stream.poll(max_messages=count - len(got), timeout_s=1.0)
    return got


def _values(messages: list[Message]) -> list[bytes | None]:
    return sorted(m.value for m in messages)


def test_a_running_broker_passes_the_startup_check(settings: KafkaSettings):
    check_broker(settings, timeout_s=10.0)


def test_a_new_consumer_of_the_same_group_resumes_after_the_commit(settings: KafkaSettings, topic: str):
    first = kafka_stream(settings, [topic], group="resume")
    first_batch = _read(first, 3)
    assert len(first_batch) == 3
    assert not first.caught_up()
    first.commit()
    first.close()

    second = kafka_stream(settings, [topic], group="resume")
    second_batch = _read(second, 2)
    assert second.caught_up()
    second.close()

    assert _values(first_batch + second_batch) == [f"v{i}".encode() for i in range(MESSAGES)]


def test_messages_that_were_not_committed_are_delivered_again(settings: KafkaSettings, topic: str):
    first = kafka_stream(settings, [topic], group="replay")
    seen = _read(first, MESSAGES)
    assert len(seen) == MESSAGES
    first.close()  # no commit: at-least-once

    second = kafka_stream(settings, [topic], group="replay")
    replayed = _read(second, MESSAGES)
    second.close()

    assert _values(replayed) == _values(seen)
