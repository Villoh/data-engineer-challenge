"""`run` serves /metrics on METRICS_PORT and gives the service the metrics backend; a port that cannot be
bound never stops the stream."""

from __future__ import annotations

import argparse
import logging

import pytest

from retail.entrypoints import stream
from tests.fakes.rejections import InMemoryRejectionSink


class FakePrometheus:
    instances: list[FakePrometheus] = []

    def __init__(self, specs=None) -> None:
        self.specs = specs
        self.served_on: list[int] = []
        self.closed = False
        FakePrometheus.instances.append(self)


@pytest.fixture
def wiring(monkeypatch):
    FakePrometheus.instances = []
    calls: dict = {"bind_error": None, "service_kwargs": None, "served": 0}
    monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "broker:9092")
    monkeypatch.setenv("SOURCE_BASE_URL", "http://source")
    monkeypatch.delenv("RETAIL_IN_DOCKER", raising=False)
    monkeypatch.delenv("METRICS_PORT", raising=False)
    monkeypatch.delenv("METRICS_SUMMARY_INTERVAL_S", raising=False)
    monkeypatch.setattr(stream, "check_broker", lambda settings: None)
    monkeypatch.setattr(stream, "ensure_topic", lambda settings, topic: None)
    monkeypatch.setattr(stream, "HttpSourceClient", lambda settings: object())
    monkeypatch.setattr(stream, "kafka_stream", lambda settings, topics, group: object())
    monkeypatch.setattr(stream, "kafka_publisher", lambda settings: object())
    monkeypatch.setattr(stream, "kafka_rejection_sink", lambda settings: InMemoryRejectionSink())
    monkeypatch.setattr(stream, "PrometheusMetrics", FakePrometheus)

    def serve_metrics(metrics, port, addr="0.0.0.0"):
        if calls["bind_error"]:
            raise calls["bind_error"]
        metrics.served_on.append(port)
        return metrics

    FakePrometheus.close = lambda self: setattr(self, "closed", True)
    monkeypatch.setattr(stream, "serve_metrics", serve_metrics)

    def service(**kwargs):
        calls["service_kwargs"] = kwargs
        return object()

    def serve(service, stop):
        calls["served"] += 1
        return 0

    monkeypatch.setattr(stream, "EnrichmentService", service)
    monkeypatch.setattr(stream, "serve", serve)
    return calls


def test_the_default_port_is_served_and_the_service_gets_the_same_backend(wiring):
    assert stream.run(argparse.Namespace()) == 0

    [backend] = FakePrometheus.instances
    assert backend.served_on == [9100]
    assert wiring["service_kwargs"]["metrics"] is backend
    assert wiring["service_kwargs"]["summary_every_s"] == 30.0


def test_a_port_in_use_is_logged_and_the_stream_still_runs(wiring, caplog):
    wiring["bind_error"] = OSError(98, "Address already in use")

    assert stream.run(argparse.Namespace()) == 0

    assert wiring["served"] == 1
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "metrics" in r.getMessage()]
    assert len(warnings) == 1
    assert "9100" in warnings[0].getMessage()
