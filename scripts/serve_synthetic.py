"""Dev tool: the real API (create_app, same uvicorn setup as `python -m retail api`) over synthetic data.

For load tests without Snowflake. Stores, countries and period come from platform/k6/params.json;
every model sells every day in every country (4000 models each), a worst case for size.

    uv run python scripts/serve_synthetic.py [--port 5000] [--workers N]
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from retail.ports.reading import Freshness, ModelDayAgg, StoreDayAgg, StoreInfo
from retail.presentation.api import WORKERS, create_app

MODELS_PER_COUNTRY = (
    4000  # a constant: uvicorn workers are fresh processes and the factory takes no arguments
)
PARAMS = json.loads((Path(__file__).parents[1] / "platform" / "k6" / "params.json").read_text())


class SyntheticReadModel:
    def __init__(self, models: int, seed: int = 1) -> None:
        self._models = models
        self._rnd = random.Random(seed)
        start, end = (date.fromisoformat(PARAMS["period"][k]) for k in ("start", "end"))
        self._dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]

    def _money(self, low: int, high: int) -> Decimal:
        return Decimal(self._rnd.randint(low, high)) / 100

    def freshness(self) -> Freshness:
        return Freshness(self._dates[-1], datetime(2026, 11, 12, tzinfo=UTC))

    def stores(self) -> Sequence[StoreInfo]:
        return [StoreInfo(code, code[:2], "EUR", "REGION") for code in PARAMS["stores"]]

    def store_days(self) -> Sequence[StoreDayAgg]:
        r = self._rnd
        return [
            StoreDayAgg(
                code, day, r.randint(50, 400), r.randint(100, 900), self._money(1000, 90000),
                self._money(1000, 90000), r.randint(0, 60), self._money(0, 5000), self._money(0, 5000),
            )
            for code in PARAMS["stores"]
            for day in self._dates
        ]  # fmt: skip

    def model_days(self) -> Iterator[ModelDayAgg]:
        r = self._rnd
        return (
            ModelDayAgg(
                country, f"M{m:05d}", f"Model {m}", f"FAMILY{m % 20}", day, r.randint(1, 30), self._money(100, 90000)
            )
            for country in PARAMS["countries"]
            for m in range(self._models)
            for day in self._dates
        )  # fmt: skip


def app_factory() -> FastAPI:
    return create_app(SyntheticReadModel(MODELS_PER_COUNTRY))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--workers", type=int, default=WORKERS)
    args = parser.parse_args()
    uvicorn.run(
        "serve_synthetic:app_factory",
        factory=True,
        app_dir=str(Path(__file__).parent),
        host="0.0.0.0",
        port=args.port,
        workers=args.workers,
    )
