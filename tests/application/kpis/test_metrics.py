"""What the API measures about its snapshot: when it was loaded, how old it is, reloads and failures."""

from __future__ import annotations

from datetime import timedelta

import pytest

from retail.application.kpis import KpiService
from retail.ports import metrics as m
from tests.application.kpis.fake_read_model import D1, LOADED_AT, FakeKpiReadModel, store_day
from tests.fakes.metrics import InMemoryMetrics


class Clock:
    def __init__(self) -> None:
        self.now = LOADED_AT + timedelta(minutes=2)

    def __call__(self):
        return self.now


@pytest.fixture
def metrics() -> InMemoryMetrics:
    return InMemoryMetrics()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def service_for(read_model, metrics, clock) -> KpiService:
    return KpiService(read_model, metrics=metrics, clock=clock)


def test_a_first_load_stamps_the_marker_and_counts_one_reload(metrics, clock):
    service = service_for(FakeKpiReadModel(), metrics, clock)

    service.refresh()

    assert metrics.gauge_value(m.API_SNAPSHOT_LOADED_TS) == pytest.approx(LOADED_AT.timestamp())
    assert metrics.counter_value(m.API_RELOADS) == 1
    assert metrics.counter_value(m.API_RELOAD_FAILURES) == 0


def test_polling_an_unchanged_marker_is_not_a_reload(metrics, clock):
    service = service_for(FakeKpiReadModel(), metrics, clock)
    service.refresh()

    service.refresh()
    service.refresh()

    assert metrics.counter_value(m.API_RELOADS) == 1


def test_a_new_marker_reloads_and_moves_the_stamp(metrics, clock):
    read_model = FakeKpiReadModel()
    service = service_for(read_model, metrics, clock)
    service.refresh()
    later = LOADED_AT + timedelta(hours=1)

    read_model.replace([store_day("ES-MAD-001", D1, tickets=7)], later)
    service.refresh()

    assert metrics.counter_value(m.API_RELOADS) == 2
    assert metrics.gauge_value(m.API_SNAPSHOT_LOADED_TS) == pytest.approx(later.timestamp())


def test_the_age_is_the_time_since_the_marker_at_the_moment_it_is_recorded(metrics, clock):
    service = service_for(FakeKpiReadModel(), metrics, clock)
    service.refresh()

    service.record_age()
    assert metrics.gauge_value(m.API_SNAPSHOT_AGE) == pytest.approx(120)

    clock.now += timedelta(minutes=5)
    service.record_age()
    assert metrics.gauge_value(m.API_SNAPSHOT_AGE) == pytest.approx(420)


def test_before_anything_is_loaded_the_age_is_not_invented(metrics, clock):
    service = service_for(FakeKpiReadModel(loaded_at=None), metrics, clock)
    service.refresh()

    service.record_age()

    assert metrics.gauge_value(m.API_SNAPSHOT_AGE) is None
    assert metrics.gauge_value(m.API_SNAPSHOT_LOADED_TS) is None
    assert metrics.counter_value(m.API_RELOADS) == 0


def test_a_failing_reload_is_counted_and_the_old_snapshot_keeps_serving(metrics, clock):
    read_model = FakeKpiReadModel()
    service = service_for(read_model, metrics, clock)
    service.refresh()

    read_model.error = ConnectionError("warehouse down")
    service.try_refresh()
    service.try_refresh()

    assert metrics.counter_value(m.API_RELOAD_FAILURES) == 2
    assert metrics.counter_value(m.API_RELOADS) == 1
    assert service.freshness() is not None
    assert metrics.gauge_value(m.API_SNAPSHOT_LOADED_TS) == pytest.approx(LOADED_AT.timestamp())


def test_without_a_backend_the_service_behaves_as_before():
    service = KpiService(FakeKpiReadModel())
    assert service.refresh() is True
    service.record_age()
