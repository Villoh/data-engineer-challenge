"""Domain value objects shared by every module. Contract owned by the lead.

Pure data: stdlib only, no I/O. Rules live in the other modules of this package.
Temporal conventions:
  - store timelines (StoreVersion) are daily: valid_from inclusive, valid_to exclusive, as dates;
  - product timelines (ProductVersion) are instants: valid_from inclusive, valid_to exclusive;
  - valid_to=None means "current".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum


class LineType(StrEnum):
    SALE = "SALE"
    RETURN = "RETURN"


class Channel(StrEnum):
    STORE = "STORE"
    ONLINE = "ONLINE"


class RejectReason(StrEnum):
    MALFORMED_JSON = "MALFORMED_JSON"  # truncated or not JSON
    NOT_A_TICKET = "NOT_A_TICKET"  # e.g. HEARTBEAT
    MISSING_FIELD = "MISSING_FIELD"
    INVALID_VALUE = "INVALID_VALUE"
    UNKNOWN_STORE = "UNKNOWN_STORE"  # no store version for the business date
    UNKNOWN_PRODUCT = "UNKNOWN_PRODUCT"  # no product version at the event time
    NO_FX_RATE = "NO_FX_RATE"  # no rate on or before the business date


@dataclass(frozen=True, slots=True)
class Rejection:
    reason: RejectReason
    detail: str


@dataclass(frozen=True, slots=True)
class TicketLine:
    """One normalized line of a pos-a ticket, before enrichment. Amounts and quantity are positive."""

    ticket_id: str
    line_no: int
    line_type: LineType
    store_code: str
    sku: str
    quantity: int
    net_amount_local: Decimal
    currency: str
    channel: Channel
    event_ts: datetime  # timezone-aware, UTC
    version: int
    exported_at: datetime  # timezone-aware, UTC


@dataclass(frozen=True, slots=True)
class StoreRecord:
    """One store as published in a daily snapshot."""

    store_code: str
    name: str
    country_code: str
    city: str
    currency: str
    timezone: str  # IANA
    pos_system: str  # pos-a | pos-b
    region: str
    format: str
    opened_on: date


@dataclass(frozen=True, slots=True)
class StoreVersion:
    record: StoreRecord
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class ProductAttrs:
    sku: str
    model_code: str
    model_name: str
    family: str
    section: str
    color_code: str
    color_name: str
    size: str
    season: str
    list_price_eur: Decimal
    status: str


@dataclass(frozen=True, slots=True)
class ProductChange:
    """One event of catalog.products. op: I (insert), U (update), D (delete; after is None)."""

    seq: int
    op: str
    changed_at: datetime  # timezone-aware, UTC
    sku: str
    after: ProductAttrs | None


@dataclass(frozen=True, slots=True)
class ProductVersion:
    attrs: ProductAttrs
    valid_from: datetime
    valid_to: datetime | None


@dataclass(frozen=True, slots=True)
class FxRate:
    rate_date: date
    currency: str
    units_per_eur: Decimal  # units of `currency` per 1 EUR; EUR itself is implicitly 1


@dataclass(frozen=True, slots=True)
class ControlTotal:
    """Daily close-of-business totals of one store, published by a system independent of the POS."""

    store_code: str
    business_date: date
    currency: str
    tickets: int  # tickets with at least one SALE line
    sales_units: int
    sales_net: Decimal  # local currency
    returns_units: int
    returns_net: Decimal  # local currency, positive


@dataclass(frozen=True, slots=True)
class EnrichedLine:
    """Same fields as GOLD.V_SALES_LINES (lowercase) plus event_ts: the value of sales.enriched."""

    ticket_id: str
    line_no: int
    line_type: LineType
    business_date: date
    store_code: str
    region: str
    sku: str
    family: str
    list_price_eur: Decimal
    channel: Channel
    quantity: int
    net_amount_local: Decimal
    currency: str
    net_amount_eur: Decimal
    event_ts: datetime

    @property
    def key(self) -> str:
        return f"{self.ticket_id}-{self.line_no}"
