"""`run` wires the rejected-topic sink from the settings and creates the topic, without letting a failure
to create it stop the stream."""

from __future__ import annotations

import argparse

import pytest

from retail.entrypoints import stream
from retail.infrastructure.kafka import TopicError
from tests.fakes.rejections import InMemoryRejectionSink


@pytest.fixture
def wiring(monkeypatch):
    calls: dict[str, object] = {"served": 0}
    sink = InMemoryRejectionSink()
    monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "broker:9092")
    monkeypatch.setenv("SOURCE_BASE_URL", "http://source")
    monkeypatch.delenv("RETAIL_IN_DOCKER", raising=False)
    monkeypatch.setenv("METRICS_PORT", "0")  # never bind a real port in a unit test
    monkeypatch.setattr(stream, "check_broker", lambda settings: None)
    monkeypatch.setattr(stream, "HttpSourceClient", lambda settings: object())
    monkeypatch.setattr(stream, "kafka_stream", lambda settings, topics, group: object())
    monkeypatch.setattr(stream, "kafka_publisher", lambda settings: object())

    def ensure(settings, topic):
        calls["ensured"] = topic
        if calls.get("ensure_fails"):
            raise TopicError(topic)

    def build_sink(settings):
        calls["sink_topic"] = settings.rejected_topic
        return sink

    def serve(service, stop):
        calls["served"] += 1
        calls["service"] = service
        return 0

    monkeypatch.setattr(stream, "ensure_topic", ensure)
    monkeypatch.setattr(stream, "kafka_rejection_sink", build_sink)
    monkeypatch.setattr(stream, "serve", serve)
    return calls


def test_the_default_rejected_topic_is_ensured_and_used(wiring, monkeypatch):
    monkeypatch.delenv("REJECTED_TOPIC", raising=False)

    assert stream.run(argparse.Namespace()) == 0

    assert wiring["ensured"] == wiring["sink_topic"] == "sales.rejected"


def test_the_topic_comes_from_the_environment(wiring, monkeypatch):
    monkeypatch.setenv("REJECTED_TOPIC", "custom.rejected")

    stream.run(argparse.Namespace())

    assert wiring["ensured"] == wiring["sink_topic"] == "custom.rejected"


def test_a_topic_that_cannot_be_created_is_logged_and_the_stream_still_runs(wiring, caplog):
    wiring["ensure_fails"] = True

    assert stream.run(argparse.Namespace()) == 0

    assert wiring["served"] == 1
    assert any("sales.rejected" in r.getMessage() for r in caplog.records)
