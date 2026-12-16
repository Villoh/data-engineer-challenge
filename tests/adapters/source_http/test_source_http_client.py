"""HttpSourceClient against httpx.MockTransport. Time is fake: sleeping advances the clock, nothing waits."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal

import httpx
import pytest

from retail.adapters.source_http.client import HttpSourceClient
from retail.config import SourceSettings
from retail.domain.models import FxRate
from retail.ports.source import (
    ChecksumMismatchError,
    ExportFile,
    NotPublishedError,
    SourceRequestError,
    SourceUnavailableError,
)

Handler = Callable[[httpx.Request], httpx.Response]


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class MaxJitter:
    """Deterministic rng: the longest delay the backoff may pick."""

    def random(self) -> float:
        return 1.0


def make_client(handler: Handler, time: FakeTime | None = None, **kwargs) -> tuple[HttpSourceClient, list]:
    """Returns the client and the list of (time, request) pairs the handler saw."""
    time = time or FakeTime()
    seen: list[tuple[float, httpx.Request]] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append((time.now, request))
        return handler(request)

    client = HttpSourceClient(
        SourceSettings(base_url="http://source.test", api_key="k-123"),
        transport=httpx.MockTransport(recording),
        sleep=time.sleep,
        clock=lambda: time.now,
        rng=MaxJitter(),
        **kwargs,
    )
    return client, seen


def unpublished_404() -> httpx.Response:
    return httpx.Response(404, json={"detail": "2026-11-05 aún no está publicado (as_of=2026-11-05)"})


# --- parsing and request shape -------------------------------------------------------------------


def test_every_request_carries_the_api_key():
    client, seen = make_client(
        lambda r: httpx.Response(
            200, json={"as_of": "2026-10-05", "period_start": "2026-10-01", "period_end": "2026-11-11"}
        )
    )
    clock = client.clock()
    assert (clock.as_of, clock.period_start, clock.period_end) == (
        date(2026, 10, 5),
        date(2026, 10, 1),
        date(2026, 11, 11),
    )
    assert seen[0][1].headers["X-API-Key"] == "k-123"
    assert seen[0][1].url.path == "/v1/clock"


def test_list_exports_asks_for_the_range_and_parses_files():
    body = {
        "files": [
            {
                "system": "pos-b",
                "export_date": "2026-10-02",
                "file": "2026-10-02.csv.gz",
                "records": 120,
                "sha256": "ab" * 32,
                "url": "/v1/exports/pos-b/2026-10-02.csv.gz",
            }
        ]
    }
    client, seen = make_client(lambda r: httpx.Response(200, json=body))
    assert client.list_exports(date(2026, 10, 1), date(2026, 10, 3)) == [
        ExportFile("pos-b", date(2026, 10, 2), "2026-10-02.csv.gz", 120, "ab" * 32)
    ]
    request = seen[0][1]
    assert request.url.path == "/v1/exports"
    assert request.url.params["from"] == "2026-10-01"
    assert request.url.params["to"] == "2026-10-03"


def test_store_snapshot_is_parsed_into_store_records():
    store = {
        "store_code": "ES-BCN-001",
        "name": "Bcn 1",
        "country_code": "ES",
        "city": "BCN",
        "currency": "EUR",
        "timezone": "Europe/Madrid",
        "pos_system": "pos-a",
        "region": "IBERIA-NORTE",
        "format": "STANDARD",
        "opened_on": "2025-08-25",
    }
    client, seen = make_client(lambda r: httpx.Response(200, json={"date": "2026-10-19", "stores": [store]}))
    snapshot = client.store_snapshot(date(2026, 10, 19))
    assert snapshot.day == date(2026, 10, 19)
    (record,) = snapshot.stores
    assert (record.store_code, record.timezone, record.region) == (
        "ES-BCN-001",
        "Europe/Madrid",
        "IBERIA-NORTE",
    )
    assert record.opened_on == date(2025, 8, 25)
    assert seen[0][1].url.params["date"] == "2026-10-19"


def test_fx_rates_are_decimals_parsed_from_strings():
    body = [{"date": "2026-10-02", "base": "EUR", "rates": {"GBP": "0.8677", "MXN": "20.4209"}}]
    client, seen = make_client(lambda r: httpx.Response(200, json=body))
    assert client.fx_rates(date(2026, 10, 1), date(2026, 10, 5)) == [
        FxRate(date(2026, 10, 2), "GBP", Decimal("0.8677")),
        FxRate(date(2026, 10, 2), "MXN", Decimal("20.4209")),
    ]
    assert seen[0][1].url.params["from"] == "2026-10-01"
    assert seen[0][1].url.params["to"] == "2026-10-05"


def test_control_totals_keep_amounts_as_decimals():
    row = {
        "store_code": "GB-LON-001",
        "business_date": "2026-10-02",
        "currency": "GBP",
        "tickets": 40,
        "sales_units": 90,
        "sales_net": "1234.50",
        "returns_units": 3,
        "returns_net": "55.10",
    }
    client, _ = make_client(lambda r: httpx.Response(200, json={"date": "2026-10-02", "stores": [row]}))
    (total,) = client.control_totals(date(2026, 10, 2))
    assert (total.store_code, total.business_date, total.tickets) == ("GB-LON-001", date(2026, 10, 2), 40)
    assert total.sales_net == Decimal("1234.50")
    assert total.returns_net == Decimal("55.10")


# --- retries, backoff, rate limit ----------------------------------------------------------------


@pytest.mark.parametrize("status", [500, 502, 503])
def test_server_errors_are_retried_with_a_growing_backoff(status: int):
    answers = iter([status, status, 200])

    def handler(request: httpx.Request) -> httpx.Response:
        if (code := next(answers)) == 200:
            return httpx.Response(
                200, json={"as_of": "2026-10-05", "period_start": "2026-10-01", "period_end": "2026-11-11"}
            )
        return httpx.Response(code, json={"error": "Upstream temporarily unavailable"})

    client, seen = make_client(handler)
    assert client.clock().as_of == date(2026, 10, 5)
    assert len(seen) == 3
    first, second = seen[1][0] - seen[0][0], seen[2][0] - seen[1][0]
    assert 0 < first < second


def test_429_honours_retry_after():
    answers = iter([429, 200])
    client, seen = make_client(
        lambda r: (
            httpx.Response(429, headers={"Retry-After": "3"}, json={"error": "Rate limit exceeded"})
            if next(answers) == 429
            else httpx.Response(200, json={"files": []})
        )
    )
    assert client.list_exports(date(2026, 10, 1), date(2026, 10, 1)) == []
    assert seen[1][0] - seen[0][0] >= 3


def test_network_errors_are_retried():
    answers = iter([httpx.ConnectError("boom"), httpx.ReadTimeout("slow")])

    def handler(request: httpx.Request) -> httpx.Response:
        outcome = next(answers, None)
        if outcome is not None:
            raise outcome
        return httpx.Response(200, json={"files": []})

    client, seen = make_client(handler)
    assert client.list_exports(date(2026, 10, 1), date(2026, 10, 1)) == []
    assert len(seen) == 3


@pytest.mark.parametrize("status", [503, 429])
def test_retries_are_bounded_then_the_source_is_declared_unavailable(status: int):
    client, seen = make_client(lambda r: httpx.Response(status, headers={"Retry-After": "1"}), max_attempts=4)
    with pytest.raises(SourceUnavailableError):
        client.clock()
    assert len(seen) == 4


def test_persistent_network_failure_is_declared_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    client, seen = make_client(handler, max_attempts=3)
    with pytest.raises(SourceUnavailableError):
        client.clock()
    assert len(seen) == 3


def test_never_sends_more_than_15_requests_in_any_second():
    client, seen = make_client(lambda r: httpx.Response(200, json={"files": []}))
    for _ in range(50):
        client.list_exports(date(2026, 10, 1), date(2026, 10, 1))
    stamps = [t for t, _ in seen]
    assert all(stamps[i + 15] - stamps[i] >= 1.0 - 1e-9 for i in range(len(stamps) - 15))


# --- 404 and client errors -----------------------------------------------------------------------


def test_a_day_not_published_yet_raises_not_published():
    client, seen = make_client(lambda r: unpublished_404())
    with pytest.raises(NotPublishedError):
        client.store_snapshot(date(2026, 11, 5))
    with pytest.raises(NotPublishedError):
        client.control_totals(date(2026, 11, 5))
    assert len(seen) == 2  # a 404 is an answer, not something to retry


def test_a_404_for_another_reason_is_not_reported_as_not_published():
    out_of_period = httpx.Response(
        404, json={"detail": "Sin datos para 2027-01-01: el origen cubre 2026-10-01..2026-11-11"}
    )
    client, seen = make_client(lambda r: out_of_period)
    with pytest.raises(SourceRequestError) as raised:
        client.store_snapshot(date(2027, 1, 1))
    assert raised.value.status == 404
    assert not isinstance(raised.value, NotPublishedError)
    assert len(seen) == 1


def test_a_bad_api_key_fails_at_once_without_retrying():
    client, seen = make_client(lambda r: httpx.Response(401, json={"detail": "Invalid or missing X-API-Key"}))
    with pytest.raises(SourceRequestError) as raised:
        client.clock()
    assert raised.value.status == 401
    assert len(seen) == 1


def test_invalid_parameters_are_a_request_error_not_a_retry():
    client, seen = make_client(lambda r: httpx.Response(400, json={"detail": "bad date"}))
    with pytest.raises(SourceRequestError) as raised:
        client.control_totals(date(2026, 10, 2))
    assert raised.value.status == 400
    assert len(seen) == 1


# --- downloads -----------------------------------------------------------------------------------

PAYLOAD = b"\x1f\x8b compressed csv"


def export_for(payload: bytes) -> ExportFile:
    return ExportFile(
        "pos-b", date(2026, 10, 2), "2026-10-02.csv.gz", 10, hashlib.sha256(payload).hexdigest()
    )


def test_download_returns_the_compressed_bytes_when_the_hash_matches():
    client, seen = make_client(lambda r: httpx.Response(200, content=PAYLOAD))
    assert client.download_export(export_for(PAYLOAD)) == PAYLOAD
    assert seen[0][1].url.path == "/v1/exports/pos-b/2026-10-02.csv.gz"


def test_download_retries_once_when_the_hash_does_not_match():
    bodies = iter([b"corrupted in transit", PAYLOAD])
    client, seen = make_client(lambda r: httpx.Response(200, content=next(bodies)))
    assert client.download_export(export_for(PAYLOAD)) == PAYLOAD
    assert len(seen) == 2


def test_download_fails_after_a_second_hash_mismatch():
    client, seen = make_client(lambda r: httpx.Response(200, content=b"always wrong"))
    with pytest.raises(ChecksumMismatchError):
        client.download_export(export_for(PAYLOAD))
    assert len(seen) == 2


def test_downloading_an_unpublished_file_raises_not_published():
    gone = httpx.Response(404, json={"detail": "Fichero no encontrado o aún no publicado"})
    client, _ = make_client(lambda r: gone)
    with pytest.raises(NotPublishedError):
        client.download_export(export_for(PAYLOAD))
