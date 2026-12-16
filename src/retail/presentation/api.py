"""HTTP entrypoint of the KPI API (contracts/serving-api.yaml). Wiring only: rules live in application."""

from __future__ import annotations

import argparse
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from http import HTTPStatus
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from retail.application.kpis import InvalidParams, KpiService, ReadModelUnavailable, StoreNotFound
from retail.config import SnowflakeSettings
from retail.ports.reading import KpiReadModel

Country = Literal["ES", "FR", "MX", "PT", "GB"]  # the enum of the contract, not a data assumption
From = Annotated[date, Query(alias="from")]
# shortcut: worker count from the CPU count, capped at 4; tune it with the load test (A6)
WORKERS = min(4, os.cpu_count() or 1)


def _problem(status: int, detail: str, title: str | None = None) -> JSONResponse:
    body = {
        "type": "about:blank",
        "title": title or HTTPStatus(status).phrase,
        "status": status,
        "detail": detail,
    }
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def create_app(read_model: KpiReadModel, poll_interval: float = 30) -> FastAPI:
    """The first load runs before the app accepts requests; a failing one does not stop it."""
    service = KpiService(read_model)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        service.try_refresh()
        stop = threading.Event()
        poller = threading.Thread(
            target=service.poll, args=(stop, poll_interval), name="kpi-poller", daemon=True
        )
        poller.start()
        yield
        stop.set()
        poller.join()

    app = FastAPI(title="Retail KPIs API", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        detail = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        return _problem(400, detail)

    @app.exception_handler(InvalidParams)
    async def _invalid_params(_: Request, error: InvalidParams) -> JSONResponse:
        return _problem(400, str(error))

    @app.exception_handler(StoreNotFound)
    async def _store_not_found(_: Request, error: StoreNotFound) -> JSONResponse:
        return _problem(404, str(error))

    @app.exception_handler(ReadModelUnavailable)
    async def _unavailable(_: Request, error: ReadModelUnavailable) -> JSONResponse:
        return _problem(503, str(error), title="Read model unavailable")

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, error: HTTPException) -> JSONResponse:
        return _problem(error.status_code, str(error.detail))

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}  # liveness only: data availability is answered by the /v1 endpoints

    @app.get("/v1/kpis/daily")
    async def country_daily(country: Country, from_: From, to: date):
        result = service.country_daily(country, from_, to)
        return {
            "country": country,
            "currency": "EUR",
            "from": from_,
            "to": to,
            "days": result.days,
            "totals": result.totals,
        }

    @app.get("/v1/stores/{store_code}/kpis")
    async def store_kpis(store_code: str, from_: From, to: date):
        result = service.store_kpis(store_code, from_, to)
        return {**asdict(result.store), "from": from_, "to": to, "days": result.days, "totals": result.totals}

    @app.get("/v1/products/top")
    async def top_products(
        country: Country, from_: From, to: date, limit: Annotated[int, Query(ge=1, le=50)] = 10
    ):
        return {
            "country": country,
            "from": from_,
            "to": to,
            "items": service.top_products(country, from_, to, limit),
        }

    @app.get("/v1/meta/freshness")
    async def freshness():
        result = service.freshness()
        if result is None:
            raise ReadModelUnavailable("nothing has been loaded into the warehouse yet")
        return result

    @app.get("/v1/stores")
    async def stores(country: Country | None = None):
        """Not in the contract: the store picker of the dashboard."""
        return {"stores": service.stores(country)}

    return app


def _read_model_from_env() -> KpiReadModel:
    # Imported here so that importing this module (and the tests of create_app) does not load the driver.
    from retail.infrastructure.snowflake.connection import connect
    from retail.infrastructure.snowflake.kpi_reader import SnowflakeKpiReadModel

    settings = SnowflakeSettings.from_env()
    return SnowflakeKpiReadModel(lambda: connect(settings, schema="GOLD", query_tag="retail-api"))


def app_from_env() -> FastAPI:
    return create_app(_read_model_from_env())


def run(_: argparse.Namespace) -> int:
    uvicorn.run(
        "retail.presentation.api:app_from_env", factory=True, host="0.0.0.0", port=5000, workers=WORKERS
    )
    return 0
