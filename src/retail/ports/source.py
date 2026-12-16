"""Port: the source system's HTTP API (exports, stores, FX, control totals, clock)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from retail.domain.models import FxRate, StoreRecord


class SourceError(Exception):
    """Base of every error a SourceClient raises, so callers never see the transport library."""


class NotPublishedError(SourceError):
    """The source has nothing (yet) for that day: 404 because the clock has not reached it."""


class SourceUnavailableError(SourceError):
    """Transient failure that outlasted the retries (5xx, 429 or network). Safe to retry later."""


class SourceRequestError(SourceError):
    """The source rejected the request and retrying cannot help (bad key, bad parameters, out of period)."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status


class ChecksumMismatchError(SourceError):
    """A downloaded export does not match the published SHA-256, even after one retry."""


@dataclass(frozen=True, slots=True)
class SourceClock:
    as_of: date
    period_start: date
    period_end: date


@dataclass(frozen=True, slots=True)
class ExportFile:
    system: str
    export_date: date
    file: str
    records: int
    sha256: str  # of the compressed file


@dataclass(frozen=True, slots=True)
class StoreSnapshot:
    day: date
    stores: tuple[StoreRecord, ...]


@dataclass(frozen=True, slots=True)
class ControlTotal:
    store_code: str
    business_date: date
    currency: str
    tickets: int
    sales_units: int
    sales_net: Decimal
    returns_units: int
    returns_net: Decimal


class SourceClient(Protocol):
    def clock(self) -> SourceClock: ...

    def list_exports(self, start: date, end: date) -> Sequence[ExportFile]:
        """Published exports with export_date in [start, end]."""
        ...

    def download_export(self, export: ExportFile) -> bytes:
        """Compressed bytes; implementations verify the sha256 and raise on mismatch."""
        ...

    def store_snapshot(self, day: date) -> StoreSnapshot:
        """Raises NotPublishedError if the day is not published yet."""
        ...

    def fx_rates(self, start: date, end: date) -> Sequence[FxRate]: ...

    def control_totals(self, day: date) -> Sequence[ControlTotal]:
        """Raises NotPublishedError if the day is not published yet."""
        ...
