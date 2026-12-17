from datetime import date

import pytest

from retail.ports import metrics as m
from retail.ports.events import PublishError
from retail.ports.source import NotPublishedError
from tests.fakes.bus import InMemoryBus
from tests.fakes.metrics import InMemoryMetrics
from tests.fakes.source import FakeSource


def test_consumer_resumes_from_the_committed_offset_and_is_caught_up_at_the_end():
    bus = InMemoryBus()
    for v in (b"a", b"b", b"c"):
        bus.publish("t", "k", v)
    first = bus.consumer(["t"], group="g")
    assert not first.caught_up()
    first.poll(max_messages=2)
    first.commit()
    first.poll(max_messages=1)  # read but not committed: redelivered after a restart
    second = bus.consumer(["t"], group="g")
    assert [m.value for m in second.poll()] == [b"c"]
    assert second.caught_up()
    assert len(bus.consumer(["t"], group="other").poll()) == 3  # groups are independent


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


def test_the_metrics_fake_refuses_the_mistakes_the_real_adapter_refuses():
    fake = InMemoryMetrics()
    fake.inc(m.STREAM_REJECTED, reason="NOT_A_TICKET")
    assert fake.counter_value(m.STREAM_REJECTED, reason="NOT_A_TICKET") == 1
    with pytest.raises(ValueError):
        fake.inc(m.STREAM_REJECTED, ticket_id="T-1")
