"""FX as-of lookup: the last published rate on or before a day."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from retail.domain.models import FxRate


def rate_as_of(currency: str, day: date, rates: Iterable[FxRate]) -> Decimal | None:
    """Units of `currency` per EUR. Weekends and holidays have no rate, so they use the previous one."""
    if currency == "EUR":
        return Decimal(1)
    published = (r for r in rates if r.currency == currency and r.rate_date <= day)
    latest = max(published, key=lambda r: r.rate_date, default=None)
    return latest.units_per_eur if latest else None
