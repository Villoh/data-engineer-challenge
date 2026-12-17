"""The Prometheus text format and the HTTP server, with prometheus_client's own parser reading it back."""

from __future__ import annotations

import socket
import urllib.error
import urllib.request

import pytest

from retail.infrastructure.metrics import PrometheusMetrics, serve_metrics
from retail.ports import metrics as m
from tests.prometheus_text import samples


def text(metrics: PrometheusMetrics) -> str:
    return metrics.render().decode()


def test_a_counter_is_exposed_with_its_labels():
    metrics = PrometheusMetrics()
    metrics.inc(m.STREAM_ENRICHED, 3)
    metrics.inc(m.STREAM_REJECTED, reason="NOT_A_TICKET")
    metrics.inc(m.STREAM_REJECTED, 2, reason="NOT_A_TICKET")

    found = samples(text(metrics))

    assert found["retail_stream_enriched_total"] == 3
    assert found['retail_stream_rejected_total{reason="NOT_A_TICKET"}'] == 3


def test_a_gauge_keeps_the_last_value_set():
    metrics = PrometheusMetrics()
    metrics.set_gauge(m.STREAM_PENDING_LINES, 5, reason="UNKNOWN_PRODUCT")
    metrics.set_gauge(m.STREAM_PENDING_LINES, 2, reason="UNKNOWN_PRODUCT")

    assert samples(text(metrics))['retail_stream_pending_lines{reason="UNKNOWN_PRODUCT"}'] == 2


def test_a_histogram_exposes_buckets_sum_and_count_around_the_challenge_limit():
    metrics = PrometheusMetrics()
    for seconds in (0.4, 3, 59, 61):
        metrics.observe(m.STREAM_PUBLISH_LATENCY, seconds)

    found = samples(text(metrics))

    assert found["retail_stream_publish_latency_seconds_count"] == 4
    assert found["retail_stream_publish_latency_seconds_sum"] == pytest.approx(123.4)
    assert found['retail_stream_publish_latency_seconds_bucket{le="60.0"}'] == 3
    assert found['retail_stream_publish_latency_seconds_bucket{le="+Inf"}'] == 4


def test_the_output_has_help_and_type_lines():
    metrics = PrometheusMetrics()
    metrics.inc(m.STREAM_ENRICHED)
    body = text(metrics)
    assert "# HELP retail_stream_enriched_total" in body
    assert "# TYPE retail_stream_enriched_total counter" in body


def test_two_instances_do_not_share_state_or_clash():
    first, second = PrometheusMetrics(), PrometheusMetrics()
    first.inc(m.STREAM_ENRICHED)
    assert samples(text(second))["retail_stream_enriched_total"] == 0


def test_only_the_given_specs_are_registered():
    body = text(PrometheusMetrics(m.API_SPECS))
    assert "retail_api_snapshot_reloads_total" in body
    assert "retail_stream_enriched_total" not in body


def test_labels_other_than_the_declared_ones_are_refused():
    metrics = PrometheusMetrics()
    with pytest.raises(ValueError, match="reason"):
        metrics.inc(m.STREAM_REJECTED, ticket_id="T-1")
    with pytest.raises(ValueError):
        metrics.inc(m.STREAM_REJECTED)


def test_a_metric_used_as_the_wrong_kind_is_refused():
    with pytest.raises(ValueError):
        PrometheusMetrics().set_gauge(m.STREAM_ENRICHED, 1)


def test_the_content_type_is_the_prometheus_text_format():
    assert PrometheusMetrics().content_type.startswith("text/plain")


# --- the server of the stream ---


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_the_server_answers_metrics_over_http_and_nothing_else():
    metrics = PrometheusMetrics()
    metrics.inc(m.STREAM_ENRICHED, 7)
    port = free_port()
    server = serve_metrics(metrics, port, addr="127.0.0.1")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
            assert response.status == 200
            assert response.headers["Content-Type"].startswith("text/plain")
            assert samples(response.read().decode())["retail_stream_enriched_total"] == 7
        metrics.inc(m.STREAM_ENRICHED)  # a later scrape sees the new value
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
            assert samples(response.read().decode())["retail_stream_enriched_total"] == 8
    finally:
        server.close()


def test_a_port_in_use_raises_oserror_for_the_caller_to_handle():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        with pytest.raises(OSError):
            serve_metrics(PrometheusMetrics(), taken.getsockname()[1], addr="127.0.0.1")


def test_closing_the_server_frees_the_port():
    port = free_port()
    serve_metrics(PrometheusMetrics(), port, addr="127.0.0.1").close()
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=1)
