"""In-memory Metrics that, like the Prometheus adapter, refuses a wrong kind or wrong label names."""

from __future__ import annotations

from collections import defaultdict

from retail.ports.metrics import MetricKind, Metrics, MetricSpec

type Series = tuple[str, tuple[tuple[str, str], ...]]


class InMemoryMetrics(Metrics):
    def __init__(self) -> None:
        self._counters: dict[Series, float] = defaultdict(float)
        self._gauges: dict[Series, float] = {}
        self._observations: dict[Series, list[float]] = defaultdict(list)

    def inc(self, spec: MetricSpec, amount: float = 1.0, **labels: str) -> None:
        self._counters[self._series(spec, MetricKind.COUNTER, labels)] += amount

    def set_gauge(self, spec: MetricSpec, value: float, **labels: str) -> None:
        self._gauges[self._series(spec, MetricKind.GAUGE, labels)] = value

    def observe(self, spec: MetricSpec, value: float, **labels: str) -> None:
        self._observations[self._series(spec, MetricKind.HISTOGRAM, labels)].append(value)

    # test helpers
    def counter_value(self, spec: MetricSpec, **labels: str) -> float:
        return self._counters.get(self._series(spec, MetricKind.COUNTER, labels), 0.0)

    def gauge_value(self, spec: MetricSpec, **labels: str) -> float | None:
        return self._gauges.get(self._series(spec, MetricKind.GAUGE, labels))

    def observations(self, spec: MetricSpec, **labels: str) -> list[float]:
        return list(self._observations.get(self._series(spec, MetricKind.HISTOGRAM, labels), []))

    def label_values(self) -> set[str]:
        series = [*self._counters, *self._gauges, *self._observations]
        return {value for _, labels in series for _, value in labels}

    @staticmethod
    def _series(spec: MetricSpec, kind: MetricKind, labels: dict[str, str]) -> Series:
        if spec.kind is not kind:
            raise ValueError(f"{spec.name} is a {spec.kind}, not a {kind}")
        if set(labels) != set(spec.labels):
            raise ValueError(f"{spec.name} takes labels {spec.labels}, got {sorted(labels)}")
        return spec.name, tuple(sorted(labels.items()))
