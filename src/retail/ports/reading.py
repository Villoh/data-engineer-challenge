"""Ports: the read side of the warehouse (gold aggregates for the API, the sales view for reconciliation)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from retail.domain.models import EnrichedLine


@dataclass(frozen=True, slots=True)
class StoreInfo:
    store_code: str
    country_code: str
    currency: str
    region: str  # current region


@dataclass(frozen=True, slots=True)
class StoreDayAgg:
    store_code: str
    business_date: date
    tickets: int  # tickets with at least one sale line
    sales_units: int
    sales_net_local: Decimal
    sales_net_eur: Decimal
    returns_units: int
    returns_net_local: Decimal
    returns_net_eur: Decimal


@dataclass(frozen=True, slots=True)
class ModelDayAgg:
    country_code: str
    model_code: str
    model_name: str
    family: str  # current family of the model
    business_date: date
    units: int
    sales_net_eur: Decimal


@dataclass(frozen=True, slots=True)
class Freshness:
    last_business_date: date
    loaded_at: datetime


class KpiReadModel(ABC):
    @abstractmethod
    def freshness(self) -> Freshness | None:
        """Cheap marker (one row). None while nothing has been loaded."""
        ...

    @abstractmethod
    def stores(self) -> Sequence[StoreInfo]: ...

    @abstractmethod
    def store_days(self) -> Sequence[StoreDayAgg]: ...

    @abstractmethod
    def model_days(self) -> Sequence[ModelDayAgg]: ...


class SalesLineReader(ABC):
    """Read side used by the reconciliation tool: every row of GOLD.V_SALES_LINES.

    The view has no event_ts, so implementations fill the Unix epoch; reconciliation ignores it.
    """

    @abstractmethod
    def sales_lines(self) -> Iterable[EnrichedLine]: ...

    @abstractmethod
    def close(self) -> None: ...
