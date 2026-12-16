"""Store timeline (SCD2) built from daily snapshots."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date

from retail.domain.models import StoreRecord, StoreVersion

type StoreTimeline = Mapping[str, tuple[StoreVersion, ...]]


def build_store_timeline(snapshots: Mapping[date, Sequence[StoreRecord]]) -> StoreTimeline:
    """A version starts on the first snapshot where any attribute differs and ends (exclusive) on the
    first snapshot where the store differs again or is missing."""
    history: dict[str, list[StoreVersion]] = {}
    for day in sorted(snapshots):
        present = {record.store_code: record for record in snapshots[day]}
        for code, versions in history.items():
            current = versions[-1]
            if current.valid_to is None and present.get(code) != current.record:
                versions[-1] = replace(current, valid_to=day)
        for code, record in present.items():
            versions = history.setdefault(code, [])
            if not versions or versions[-1].valid_to is not None:
                versions.append(StoreVersion(record, valid_from=day, valid_to=None))
    return {code: tuple(versions) for code, versions in history.items()}


def store_at(timeline: StoreTimeline, store_code: str, day: date) -> StoreVersion | None:
    """The version in force on `day`, strictly: None before the store was seen or after it left."""
    for version in timeline.get(store_code, ()):
        if version.valid_from <= day and (version.valid_to is None or day < version.valid_to):
            return version
    return None


def store_for_sale(timeline: StoreTimeline, store_code: str, day: date) -> StoreVersion | None:
    """The store attributes for a sale on `day`. The sale is never lost to a late or missing snapshot:
    before the first version it gets the first one, after the store left, the last known one."""
    versions = timeline.get(store_code, ())
    started = [v for v in versions if v.valid_from <= day]
    if started:
        return started[-1]
    return versions[0] if versions else None
