"""In-memory KpiReadModel with a small, hand-checkable dataset (2026-10-01..02 in ES and GB)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

from retail.ports.reading import Freshness, KpiReadModel, ModelDayAgg, StoreDayAgg, StoreInfo

D1, D2, D3, D4 = date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 3), date(2026, 10, 4)
LOADED_AT = datetime(2026, 10, 5, 6, 0, tzinfo=UTC)

MAD = StoreInfo("ES-MAD-001", "ES", "EUR", "IBERIA-CENTRO")
BCN = StoreInfo("ES-BCN-001", "ES", "EUR", "IBERIA-ESTE")
LON = StoreInfo("GB-LON-001", "GB", "GBP", "UK")


def store_day(store: str, day: date, **values: int | Decimal | str) -> StoreDayAgg:
    zero = {
        "tickets": 0,
        "sales_units": 0,
        "sales_net_local": Decimal("0"),
        "sales_net_eur": Decimal("0"),
        "returns_units": 0,
        "returns_net_local": Decimal("0"),
        "returns_net_eur": Decimal("0"),
    }
    return StoreDayAgg(store_code=store, business_date=day, **(zero | values))


def model_day(
    country: str, model: str, day: date, units: int, sales: str, name: str = "", family: str = "F"
) -> ModelDayAgg:
    return ModelDayAgg(country, model, name or f"Model {model}", family, day, units, Decimal(sales))


def sample_store_days() -> list[StoreDayAgg]:
    d = Decimal
    return [
        store_day(
            "ES-MAD-001",
            D1,
            tickets=3,
            sales_units=5,
            sales_net_local=d("100.00"),
            sales_net_eur=d("100.00"),
            returns_units=1,
            returns_net_local=d("10.00"),
            returns_net_eur=d("10.00"),
        ),
        store_day(
            "ES-MAD-001", D2, tickets=2, sales_units=4, sales_net_local=d("50.50"), sales_net_eur=d("50.50")
        ),
        store_day(
            "ES-BCN-001", D1, tickets=1, sales_units=2, sales_net_local=d("30.00"), sales_net_eur=d("30.00")
        ),
        store_day(
            "GB-LON-001",
            D1,
            tickets=4,
            sales_units=6,
            sales_net_local=d("200.00"),
            sales_net_eur=d("230.00"),
            returns_units=2,
            returns_net_local=d("20.00"),
            returns_net_eur=d("23.00"),
        ),
    ]


def sample_model_days() -> list[ModelDayAgg]:
    return [
        model_day("ES", "M1", D1, 5, "100.00", name="Camisa", family="BASICOS"),
        model_day(
            "ES", "M1", D2, 3, "60.00", name="Camisa", family="CAMISAS"
        ),  # family changed: current wins
        model_day("ES", "M2", D1, 2, "160.00", name="Abrigo", family="ABRIGOS"),
        model_day("ES", "M3", D2, 1, "160.00", name="Falda", family="FALDAS"),  # ties with M2
        model_day("GB", "M1", D1, 6, "230.00", name="Camisa", family="CAMISAS"),
    ]


class FakeKpiReadModel(KpiReadModel):
    def __init__(
        self,
        stores: Sequence[StoreInfo] = (MAD, BCN, LON),
        store_days: Sequence[StoreDayAgg] | None = None,
        model_days: Sequence[ModelDayAgg] | None = None,
        loaded_at: datetime | None = LOADED_AT,
        last_business_date: date = D2,
    ) -> None:
        self._stores = list(stores)
        self._store_days = sample_store_days() if store_days is None else list(store_days)
        self._model_days = sample_model_days() if model_days is None else list(model_days)
        self.loaded_at = loaded_at
        self.last_business_date = last_business_date
        self.snapshot_reads = 0
        self.error: Exception | None = None  # raised by every read, like an unreachable warehouse

    def freshness(self) -> Freshness | None:
        if self.error:
            raise self.error
        if self.loaded_at is None:
            return None
        return Freshness(self.last_business_date, self.loaded_at)

    def stores(self) -> Sequence[StoreInfo]:
        return self._stores

    def store_days(self) -> Sequence[StoreDayAgg]:
        if self.error:
            raise self.error
        self.snapshot_reads += 1
        return self._store_days

    def model_days(self) -> Sequence[ModelDayAgg]:
        return self._model_days

    def replace(self, store_days: Sequence[StoreDayAgg], loaded_at: datetime) -> None:
        """Simulates a new pipeline run: new aggregates and a new loaded_at marker."""
        self._store_days = list(store_days)
        self.loaded_at = loaded_at
