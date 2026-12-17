from datetime import date

import pytest

from retail.ports import metrics as m
from retail.ports.events import PublishError
from retail.ports.rejections import RejectionSink
from retail.ports.source import NotPublishedError
from tests.fakes.bus import InMemoryBus
from tests.fakes.metrics import InMemoryMetrics
from tests.fakes.rejections import InMemoryRejectionSink
from tests.fakes.source import FakeSource


def test_consumer_reads_published_messages_in_order_per_topic():
    bus = InMemoryBus()
    bus.publish("t", "k1", b"a")
    bus.publish("t", "k2", b"b")
    c = bus.consumer(["t"], group="g")
    assert [m.value for m in c.poll()] == [b"a", b"b"]
    assert c.poll() == []


def test_caught_up_only_after_the_end_offsets_are_consumed():
    bus = InMemoryBus()
    bus.publish("t", "k", b"a")
    c = bus.consumer(["t"], group="g")
    assert not c.caught_up()
    c.poll()
    assert c.caught_up()


def test_a_new_consumer_of_the_same_group_resumes_from_the_committed_offset():
    bus = InMemoryBus()
    for v in (b"a", b"b", b"c"):
        bus.publish("t", "k", v)
    first = bus.consumer(["t"], group="g")
    first.poll(max_messages=2)
    first.commit()
    first.poll(max_messages=1)  # read but not committed: redelivered after a restart
    second = bus.consumer(["t"], group="g")
    assert [m.value for m in second.poll()] == [b"c"]


def test_groups_are_independent():
    bus = InMemoryBus()
    bus.publish("t", "k", b"a")
    bus.consumer(["t"], group="g1").poll()
    assert len(bus.consumer(["t"], group="g2").poll()) == 1


def test_latest_by_key_keeps_the_last_message_per_key():
    bus = InMemoryBus()
    bus.publish("t", "k", b"v1")
    bus.publish("t", "k", b"v2")
    bus.publish("t", "other", b"x")
    assert bus.latest_by_key("t") == {"k": b"v2", "other": b"x"}


def test_flush_raises_when_the_bus_is_set_to_fail():
    bus = InMemoryBus()
    bus.fail_flush = True
    bus.publish("t", "k", b"a")
    with pytest.raises(PublishError):
        bus.flush()


def test_fake_source_hides_days_the_clock_has_not_reached():
    src = FakeSource(as_of=date(2026, 10, 3), control_totals={date(2026, 10, 2): [], date(2026, 10, 3): []})
    assert src.control_totals(date(2026, 10, 2)) == []
    with pytest.raises(NotPublishedError):
        src.control_totals(date(2026, 10, 3))


def test_the_rejection_sink_fake_implements_the_port_and_records_what_is_published():
    sink = InMemoryRejectionSink()
    assert isinstance(sink, RejectionSink)
    sink.publish("pos-a.tickets/0/1", b'{"reason":"NOT_A_TICKET"}')
    assert sink.documents() == [("pos-a.tickets/0/1", {"reason": "NOT_A_TICKET"})]
    sink.fail_publish = True
    with pytest.raises(PublishError):
        sink.publish("k", b"v")


def test_the_metrics_fake_refuses_the_mistakes_the_real_adapter_refuses():
    fake = InMemoryMetrics()
    fake.inc(m.STREAM_REJECTED, reason="NOT_A_TICKET")
    assert fake.counter_value(m.STREAM_REJECTED, reason="NOT_A_TICKET") == 1
    with pytest.raises(ValueError):
        fake.inc(m.STREAM_REJECTED, ticket_id="T-1")
    with pytest.raises(ValueError):
        fake.set_gauge(m.STREAM_ENRICHED, 1)
