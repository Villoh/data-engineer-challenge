"""Port: record counters, gauges and histograms. The catalog below is the single list of what is measured.

Labels are fixed per metric and carry only small closed sets (a reject reason code), never an id.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum


class MetricKind(StrEnum):
    COUNTER = "counter"
    GAUGE = "gauge"
    HISTOGRAM = "histogram"


@dataclass(frozen=True, slots=True)
class MetricSpec:
    name: str
    kind: MetricKind
    help: str
    labels: tuple[str, ...] = ()
    buckets: tuple[float, ...] = ()


def _counter(name: str, help: str, *labels: str) -> MetricSpec:
    return MetricSpec(name, MetricKind.COUNTER, help, labels)


def _gauge(name: str, help: str, *labels: str) -> MetricSpec:
    return MetricSpec(name, MetricKind.GAUGE, help, labels)


# What the challenge allows from the input message to its enriched message: the one place this number lives.
PUBLISH_LIMIT_S = 60.0
_LATENCY_BUCKETS = (0.5, 1.0, 2.0, 5.0, 10.0, 30.0, PUBLISH_LIMIT_S, 120.0, 300.0, 900.0, 3600.0)

# --- stream ---
STREAM_ENRICHED = _counter("retail_stream_enriched_total", "Enriched lines published to sales.enriched")
STREAM_REJECTED = _counter(
    "retail_stream_rejected_total",
    "Final rejections by reason (a line waiting for a product is not one)",
    "reason",
)
STREAM_REJECTS_PUBLISHED = _counter(
    "retail_stream_rejects_published_total", "Rejections delivered to the rejected topic"
)
STREAM_REJECT_PUBLISH_FAILURES = _counter(
    "retail_stream_reject_publish_failures_total",
    "Rejections that could not be delivered to the rejected topic",
)
STREAM_PUBLISH_LATENCY = MetricSpec(
    "retail_stream_publish_latency_seconds",
    MetricKind.HISTOGRAM,
    "Input message timestamp to the ack of its first enriched message",
    buckets=_LATENCY_BUCKETS,
)
STREAM_PUBLISH_OVER_LIMIT = _counter(
    "retail_stream_publish_over_limit_total", f"Lines whose publish latency exceeded {PUBLISH_LIMIT_S:g} s"
)
STREAM_PENDING_LINES = _gauge(
    "retail_stream_pending_lines",
    "Lines kept pending for reference data that is missing, by reason",
    "reason",
)
STREAM_UNSETTLED_LINES = _gauge(
    "retail_stream_unsettled_lines", "Lines still tracked because they may change (pending or recent)"
)
STREAM_PENDING_OLDEST_AGE = _gauge(
    "retail_stream_pending_oldest_age_seconds", "Age of the oldest pending line, 0 when there is none"
)
STREAM_LAST_STEP_TS = _gauge(
    "retail_stream_last_step_timestamp_seconds",
    "Unix time the last cycle finished: stuck stream if it stops moving",
)
STREAM_LAST_PUBLISH_TS = _gauge(
    "retail_stream_last_publish_timestamp_seconds",
    "Unix time of the last cycle that published an enriched line",
)
STREAM_CAUGHT_UP = _gauge("retail_stream_caught_up", "1 when the input topic is drained, 0 when there is lag")

STREAM_SPECS = (
    STREAM_ENRICHED,
    STREAM_REJECTED,
    STREAM_REJECTS_PUBLISHED,
    STREAM_REJECT_PUBLISH_FAILURES,
    STREAM_PUBLISH_LATENCY,
    STREAM_PUBLISH_OVER_LIMIT,
    STREAM_PENDING_LINES,
    STREAM_UNSETTLED_LINES,
    STREAM_PENDING_OLDEST_AGE,
    STREAM_LAST_STEP_TS,
    STREAM_LAST_PUBLISH_TS,
    STREAM_CAUGHT_UP,
)

# --- API ---
API_RELOADS = _counter("retail_api_snapshot_reloads_total", "Snapshot reloads from the warehouse")
API_RELOAD_FAILURES = _counter(
    "retail_api_snapshot_reload_failures_total", "Refreshes that failed; the previous snapshot keeps serving"
)
API_SNAPSHOT_LOADED_TS = _gauge(
    "retail_api_snapshot_loaded_timestamp_seconds",
    "loaded_at marker of the served snapshot; 0 = never loaded",
)
API_SNAPSHOT_AGE = _gauge(
    "retail_api_snapshot_age_seconds", "Seconds since the loaded_at marker, computed at every scrape"
)

API_SPECS = (API_RELOADS, API_RELOAD_FAILURES, API_SNAPSHOT_LOADED_TS, API_SNAPSHOT_AGE)


class Metrics(ABC):
    """Every call names a MetricSpec of the catalog; a wrong kind or wrong label names is a ValueError."""

    @abstractmethod
    def inc(self, spec: MetricSpec, amount: float = 1.0, **labels: str) -> None: ...

    @abstractmethod
    def set_gauge(self, spec: MetricSpec, value: float, **labels: str) -> None: ...

    @abstractmethod
    def observe(self, spec: MetricSpec, value: float, **labels: str) -> None: ...


class NoOpMetrics(Metrics):
    """The default: the code measures and nobody listens."""

    def inc(self, spec: MetricSpec, amount: float = 1.0, **labels: str) -> None:
        pass

    def set_gauge(self, spec: MetricSpec, value: float, **labels: str) -> None:
        pass

    def observe(self, spec: MetricSpec, value: float, **labels: str) -> None:
        pass
