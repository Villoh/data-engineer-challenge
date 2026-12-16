"""SourceClient over the source system's HTTP API.

The source is deliberately flaky (about 2 % of calls fail with 5xx, 429 above 20 requests/second per client),
so every call goes through one place that spaces requests, retries transient failures with backoff and turns
the rest into the port's errors. Nothing from httpx escapes this module.
"""

from __future__ import annotations

import hashlib
import logging
import random
import re
import threading
import time
from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from retail.config import SourceSettings
from retail.domain.models import FxRate, StoreRecord
from retail.ports.source import (
    ChecksumMismatchError,
    ControlTotal,
    ExportFile,
    NotPublishedError,
    SourceClient,
    SourceClock,
    SourceRequestError,
    SourceUnavailableError,
    StoreSnapshot,
)

log = logging.getLogger(__name__)

# Under the source's 20 requests/second limit, with margin.
MIN_REQUEST_INTERVAL = 1 / 15
BACKOFF_CAP_SECONDS = 8.0
# The server words it "aún no está publicado" (days) and "aún no publicado" (files).
NOT_PUBLISHED = re.compile(r"aún no (está )?publicado", re.IGNORECASE)


class HttpSourceClient(SourceClient):
    def __init__(
        self,
        settings: SourceSettings,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
        max_attempts: int = 5,
        backoff_base: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        rng: random.Random | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=settings.base_url,
            headers={"X-API-Key": settings.api_key},
            timeout=timeout,
            transport=transport,
        )
        self._max_attempts, self._backoff_base = max_attempts, backoff_base
        self._sleep, self._clock = sleep, clock
        self._rng = rng or random.Random()
        self._slot_lock = threading.Lock()
        self._next_slot = 0.0

    def clock(self) -> SourceClock:
        return self._get("/v1/clock", None, _clock)

    def list_exports(self, start: date, end: date) -> Sequence[ExportFile]:
        return self._get("/v1/exports", {"from": start.isoformat(), "to": end.isoformat()}, _exports)

    def download_export(self, export: ExportFile) -> bytes:
        for _ in range(2):  # one retry: a corrupted transfer is not worth more
            data = self._get(f"/v1/exports/{export.system}/{export.file}", None, _raw_bytes)
            if hashlib.sha256(data).hexdigest() == export.sha256.lower():
                return data
            log.warning("export checksum mismatch file=%s", export.file)
        raise ChecksumMismatchError(f"{export.file}: sha256 differs from the published {export.sha256}")

    def store_snapshot(self, day: date) -> StoreSnapshot:
        return self._get("/v1/stores/snapshot", {"date": day.isoformat()}, _snapshot)

    def fx_rates(self, start: date, end: date) -> Sequence[FxRate]:
        return self._get("/v1/fx-rates", {"from": start.isoformat(), "to": end.isoformat()}, _fx_rates)

    def control_totals(self, day: date) -> Sequence[ControlTotal]:
        return self._get("/v1/control-totals", {"date": day.isoformat()}, _control_totals)

    def _get[T](self, path: str, params: dict[str, str] | None, parse: Callable[[httpx.Response], T]) -> T:
        """GET with retries. `parse` turns the response into the result; a ValueError from it means the body
        was not what a healthy source sends (e.g. a proxy's HTML page), which is retried like a 5xx."""
        for attempt in range(1, self._max_attempts + 1):
            self._wait_for_slot()
            retry_after: float | None = None
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as exc:
                failure = type(exc).__name__
            else:
                if response.is_success:
                    try:
                        return parse(response)
                    except ValueError:
                        failure = "body is not JSON"
                elif response.status_code != 429 and response.status_code < 500:
                    raise _request_error(response)
                else:
                    failure = f"HTTP {response.status_code}"
                    retry_after = _retry_after(response)
            if attempt < self._max_attempts:
                delay = retry_after if retry_after is not None else self._backoff(attempt)
                log.warning(
                    "source call failed path=%s failure=%s attempt=%d delay=%.2f",
                    path,
                    failure,
                    attempt,
                    delay,
                )
                self._sleep(delay)
        raise SourceUnavailableError(f"{path}: {failure} after {self._max_attempts} attempts")

    def _wait_for_slot(self) -> None:
        with self._slot_lock:
            now = self._clock()
            slot = max(now, self._next_slot)
            self._next_slot = slot + MIN_REQUEST_INTERVAL
        if slot > now:
            self._sleep(slot - now)

    def _backoff(self, attempt: int) -> float:
        ceiling = min(BACKOFF_CAP_SECONDS, self._backoff_base * 2 ** (attempt - 1))
        return ceiling / 2 + self._rng.random() * ceiling / 2  # half fixed, half jitter


def _retry_after(response: httpx.Response) -> float | None:
    # shortcut: only the delay-seconds form (all the source sends); an HTTP-date falls back to the backoff
    try:
        return max(0.0, float(response.headers["Retry-After"]))
    except (KeyError, ValueError):
        return None


def _request_error(response: httpx.Response) -> SourceRequestError | NotPublishedError:
    try:
        detail = str(response.json()["detail"])
    except (ValueError, KeyError, TypeError):
        detail = response.text
    if response.status_code == 404 and NOT_PUBLISHED.search(detail):
        return NotPublishedError(detail)
    return SourceRequestError(response.status_code, detail)


def _raw_bytes(response: httpx.Response) -> bytes:
    return response.content


def _json_body[T](parse: Callable[[Any], T]) -> Callable[[httpx.Response], T]:
    """Decode the JSON body, then parse it. A body of another shape is a request error: asking again would
    not change it. A body that is not JSON at all stays a ValueError, which the caller retries."""

    def parse_response(response: httpx.Response) -> T:
        body = response.json()
        try:
            return parse(body)
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            raise SourceRequestError(response.status_code, f"unexpected response shape: {exc!r}") from exc

    return parse_response


@_json_body
def _clock(body: Any) -> SourceClock:
    return SourceClock(
        date.fromisoformat(body["as_of"]),
        date.fromisoformat(body["period_start"]),
        date.fromisoformat(body["period_end"]),
    )


@_json_body
def _exports(body: Any) -> list[ExportFile]:
    return [
        ExportFile(f["system"], date.fromisoformat(f["export_date"]), f["file"], f["records"], f["sha256"])
        for f in body["files"]
    ]


@_json_body
def _snapshot(body: Any) -> StoreSnapshot:
    stores = tuple(_store_record(s) for s in body["stores"])
    return StoreSnapshot(date.fromisoformat(body["date"]), stores)


@_json_body
def _fx_rates(body: Any) -> list[FxRate]:
    return [
        FxRate(date.fromisoformat(day["date"]), currency, Decimal(rate))
        for day in body
        for currency, rate in day["rates"].items()
    ]


@_json_body
def _control_totals(body: Any) -> list[ControlTotal]:
    return [
        ControlTotal(
            s["store_code"],
            date.fromisoformat(s["business_date"]),
            s["currency"],
            s["tickets"],
            s["sales_units"],
            Decimal(s["sales_net"]),
            s["returns_units"],
            Decimal(s["returns_net"]),
        )
        for s in body["stores"]
    ]


def _store_record(raw: dict[str, str]) -> StoreRecord:
    return StoreRecord(
        store_code=raw["store_code"],
        name=raw["name"],
        country_code=raw["country_code"],
        city=raw["city"],
        currency=raw["currency"],
        timezone=raw["timezone"],
        pos_system=raw["pos_system"],
        region=raw["region"],
        format=raw["format"],
        opened_on=date.fromisoformat(raw["opened_on"]),
    )
