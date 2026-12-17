"""Metrics port over prometheus_client: an own registry per instance, text exposition, a small HTTP server."""

from __future__ import annotations

from collections.abc import Sequence
from threading import Thread
from typing import Any
from wsgiref.simple_server import WSGIServer

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from prometheus_client import start_http_server as _start_http_server

from retail.ports.metrics import API_SPECS, STREAM_SPECS, MetricKind, Metrics, MetricSpec


class PrometheusMetrics(Metrics):
    def __init__(self, specs: Sequence[MetricSpec] = (*STREAM_SPECS, *API_SPECS)) -> None:
        # Unlabeled series exist from the start (a counter shows 0 instead of being absent).
        self._registry = CollectorRegistry(auto_describe=False)
        self._metrics: dict[str, tuple[MetricSpec, Any]] = {
            spec.name: (spec, self._create(spec)) for spec in specs
        }

    @property
    def content_type(self) -> str:
        return CONTENT_TYPE_LATEST

    def render(self) -> bytes:
        return generate_latest(self._registry)

    def inc(self, spec: MetricSpec, amount: float = 1.0, **labels: str) -> None:
        self._series(spec, MetricKind.COUNTER, labels).inc(amount)

    def set_gauge(self, spec: MetricSpec, value: float, **labels: str) -> None:
        self._series(spec, MetricKind.GAUGE, labels).set(value)

    def observe(self, spec: MetricSpec, value: float, **labels: str) -> None:
        self._series(spec, MetricKind.HISTOGRAM, labels).observe(value)

    def _create(self, spec: MetricSpec) -> Any:
        args = (spec.name, spec.help, spec.labels)
        kwargs = {"registry": self._registry}
        if spec.kind is MetricKind.COUNTER:
            return Counter(*args, **kwargs)
        if spec.kind is MetricKind.GAUGE:
            return Gauge(*args, **kwargs)
        return Histogram(*args, buckets=spec.buckets, **kwargs)

    def _series(self, spec: MetricSpec, kind: MetricKind, labels: dict[str, str]) -> Any:
        if spec.kind is not kind:
            raise ValueError(f"{spec.name} is a {spec.kind}, not a {kind}")
        if set(labels) != set(spec.labels):
            raise ValueError(f"{spec.name} takes labels {spec.labels}, got {sorted(labels)}")
        if spec.name not in self._metrics:
            raise ValueError(f"{spec.name} is not registered in this instance")
        metric = self._metrics[spec.name][1]
        return metric.labels(**labels) if labels else metric


class MetricsServer:
    def __init__(self, server: WSGIServer, thread: Thread) -> None:
        self._server, self._thread = server, thread

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def serve_metrics(metrics: PrometheusMetrics, port: int, addr: str = "0.0.0.0") -> MetricsServer:
    """Serve the registry on `port` from a daemon thread. A port in use raises OSError."""
    server, thread = _start_http_server(port, addr, registry=metrics._registry)
    return MetricsServer(server, thread)
