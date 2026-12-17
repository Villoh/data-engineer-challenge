"""GET /metrics of the API: outside the OpenAPI, and the contract responses stay exactly as they were."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from retail.entrypoints.api import create_app
from tests.application.kpis.fake_read_model import FakeKpiReadModel
from tests.prometheus_text import samples

PERIOD = "from=2026-10-01&to=2026-10-04"


def client(read_model: FakeKpiReadModel | None = None) -> TestClient:
    return TestClient(create_app(read_model or FakeKpiReadModel(), poll_interval=60))


def scraped(test_client: TestClient) -> dict[str, float]:
    return {name.split("{")[0]: value for name, value in samples(test_client.get("/metrics").text).items()}


def test_metrics_answers_with_the_prometheus_text_format():
    with client() as c:
        response = c.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "# TYPE retail_api_snapshot_reloads_total counter" in response.text


def test_metrics_reports_the_snapshot_that_was_loaded_at_startup():
    with client() as c:
        found = scraped(c)

    assert found["retail_api_snapshot_reloads_total"] == 1
    assert found["retail_api_snapshot_loaded_timestamp_seconds"] > 0
    assert found["retail_api_snapshot_age_seconds"] > 0  # the fixture marker is in the past


def test_every_scrape_computes_the_age_again():
    with client() as c:
        first = scraped(c)["retail_api_snapshot_age_seconds"]
        second = scraped(c)["retail_api_snapshot_age_seconds"]

    assert second >= first


def test_a_failed_first_load_is_visible_and_nothing_is_stamped():
    read_model = FakeKpiReadModel()
    read_model.error = ConnectionError("object does not exist")
    with client(read_model) as c:
        response = c.get("/metrics")
        found = scraped(c)

    assert response.status_code == 200
    assert found["retail_api_snapshot_reload_failures_total"] >= 1
    assert found["retail_api_snapshot_loaded_timestamp_seconds"] == 0  # 0 = never loaded
    assert found["retail_api_snapshot_age_seconds"] == 0


def test_a_scrape_while_the_warehouse_is_down_still_answers_with_the_failure_counter():
    read_model = FakeKpiReadModel()
    with TestClient(create_app(read_model, poll_interval=0.01)) as c:
        before = scraped(c)["retail_api_snapshot_reload_failures_total"]
        read_model.error = ConnectionError("warehouse down")
        deadline = time.monotonic() + 5
        while (
            scraped(c)["retail_api_snapshot_reload_failures_total"] == before and time.monotonic() < deadline
        ):
            time.sleep(0.01)
        response = c.get("/metrics")

    assert response.status_code == 200
    assert scraped_value(response.text, "retail_api_snapshot_reload_failures_total") > before
    assert scraped_value(response.text, "retail_api_snapshot_age_seconds") > 0  # the old snapshot still ages


def scraped_value(text: str, name: str) -> float:
    return samples(text)[name]


def test_metrics_is_not_part_of_the_openapi():
    with client() as c:
        assert "/metrics" not in c.get("/openapi.json").json()["paths"]


def test_the_contract_endpoints_are_unchanged_by_the_metrics():
    with client() as c:
        ok = c.get(f"/v1/kpis/daily?country=ES&{PERIOD}")
        bad = c.get(f"/v1/kpis/daily?country=XX&{PERIOD}")
        unknown = c.get(f"/v1/stores/NOPE/kpis?{PERIOD}")

    assert ok.status_code == 200
    assert bad.status_code == 400
    assert bad.headers["content-type"].startswith("application/problem+json")
    assert unknown.status_code == 404
    assert unknown.headers["content-type"].startswith("application/problem+json")


def test_requests_do_not_add_labels_per_path_or_store():
    with client() as c:
        c.get(f"/v1/stores/ES-MAD-001/kpis?{PERIOD}")
        body = c.get("/metrics").text

    assert "ES-MAD-001" not in body
