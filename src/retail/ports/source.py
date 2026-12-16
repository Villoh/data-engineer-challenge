"""Port: the source system's HTTP API (exports, stores, FX, control totals, clock)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from retail.domain.models import ControlTotal as ControlTotal  # re-exported: the port returns it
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


class SourceClient(ABC):
    @abstractmethod
    def clock(self) -> SourceClock: ...

    @abstractmethod
    def list_exports(self, start: date, end: date) -> Sequence[ExportFile]:
        """Published exports with export_date in [start, end]."""
        ...

    @abstractmethod
    def download_export(self, export: ExportFile) -> bytes:
        """Compressed bytes; implementations verify the sha256 and raise on mismatch."""
        ...

    @abstractmethod
    def store_snapshot(self, day: date) -> StoreSnapshot:
        """Raises NotPublishedError if the day is not published yet."""
        ...

    @abstractmethod
    def fx_rates(self, start: date, end: date) -> Sequence[FxRate]: ...

    @abstractmethod
    def control_totals(self, day: date) -> Sequence[ControlTotal]:
        """Raises NotPublishedError if the day is not published yet."""
        ...
