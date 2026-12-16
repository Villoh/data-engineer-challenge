"""Business date: the calendar day of an instant in the store's own timezone."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo


def business_date(event_ts: datetime, tz_name: str) -> date:
    if event_ts.tzinfo is None:
        raise ValueError("event_ts must be timezone-aware")
    return event_ts.astimezone(ZoneInfo(tz_name)).date()
