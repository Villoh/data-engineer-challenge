"""Dict-backed SourceClient. A day is published when the clock is after it, like the real source."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from retail.domain.models import FxRate
from retail.ports.source import (
    ControlTotal,
    ExportFile,
    NotPublishedError,
    SourceClient,
    SourceClock,
    StoreSnapshot,
)


class FakeSource(SourceClient):
    def __init__(
        self,
        as_of: date,
        *,
        period_start: date = date(2026, 10, 1),
        period_end: date = date(2026, 11, 11),
        exports: list[ExportFile] | None = None,
        export_payloads: dict[str, bytes] | None = None,
        snapshots: dict[date, StoreSnapshot] | None = None,
        fx: list[FxRate] | None = None,
        control_totals: dict[date, list[ControlTotal]] | None = None,
    ) -> None:
        self.as_of, self.period_start, self.period_end = as_of, period_start, period_end
        self.exports = exports or []
        self.export_payloads = export_payloads or {}
        self.snapshots = snapshots or {}
        self.fx = fx or []
        self.control_totals_by_day = control_totals or {}

    def _published(self, day: date) -> bool:
        return day < self.as_of

    def clock(self) -> SourceClock:
        return SourceClock(self.as_of, self.period_start, self.period_end)

    def list_exports(self, start: date, end: date) -> Sequence[ExportFile]:
        return [e for e in self.exports if start <= e.export_date <= end and self._published(e.export_date)]

    def download_export(self, export: ExportFile) -> bytes:
        if not self._published(export.export_date):
            raise NotPublishedError(export.file)
        return self.export_payloads[export.file]

    def store_snapshot(self, day: date) -> StoreSnapshot:
        if not self._published(day) or day not in self.snapshots:
            raise NotPublishedError(str(day))
        return self.snapshots[day]

    def fx_rates(self, start: date, end: date) -> Sequence[FxRate]:
        return [r for r in self.fx if start <= r.rate_date <= end and self._published(r.rate_date)]

    def control_totals(self, day: date) -> Sequence[ControlTotal]:
        if not self._published(day) or day not in self.control_totals_by_day:
            raise NotPublishedError(str(day))
        return self.control_totals_by_day[day]
