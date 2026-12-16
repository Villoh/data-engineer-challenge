"""Query results. Amounts are already rounded: 2 decimals, ROUND_HALF_UP (returns_rate: 4)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from retail.ports.reading import StoreInfo


@dataclass(frozen=True, slots=True)
class CountryTotals:
    tickets: int
    sales_units: int
    sales_net_eur: Decimal
    returns_net_eur: Decimal


@dataclass(frozen=True, slots=True)
class CountryDay(CountryTotals):
    date: date
    has_data: bool


@dataclass(frozen=True, slots=True)
class CountryDaily:
    days: list[CountryDay]
    totals: CountryTotals


@dataclass(frozen=True, slots=True)
class StoreTotals:
    tickets: int
    sales_units: int
    sales_net_local: Decimal
    sales_net_eur: Decimal
    returns_units: int
    returns_net_local: Decimal
    returns_rate: Decimal | None  # returns_units / sales_units, None without sales


@dataclass(frozen=True, slots=True)
class StoreDay:
    date: date
    has_data: bool
    tickets: int
    sales_units: int
    sales_net_local: Decimal
    sales_net_eur: Decimal
    returns_units: int
    returns_net_local: Decimal


@dataclass(frozen=True, slots=True)
class StoreKpis:
    store: StoreInfo
    days: list[StoreDay]
    totals: StoreTotals


@dataclass(frozen=True, slots=True)
class TopProduct:
    rank: int
    model_code: str
    model_name: str
    family: str  # current family
    units: int
    sales_net_eur: Decimal
