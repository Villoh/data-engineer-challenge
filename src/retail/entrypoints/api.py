"""HTTP entrypoint of the KPI API (contracts/serving-api.yaml). Wiring only: rules live in application."""

from __future__ import annotations

import argparse
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

import uvicorn
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException

from retail.application.kpis import KpiService, responses
from retail.application.kpis.errors import BUSINESS_ERRORS, business_problem, invalid_request, problem
from retail.application.kpis.responses import DEFAULT_TOP_LIMIT, MAX_TOP_LIMIT, Country
from retail.config import SnowflakeSettings
from retail.infrastructure.metrics import PrometheusMetrics
from retail.ports.metrics import API_SPECS
from retail.ports.reading import KpiReadModel

From = Annotated[date, Query(alias="from")]
# shortcut: worker count from the CPU count, capped at 4; tune it with the load test (A6)
WORKERS = min(4, os.cpu_count() or 1)


def _problem(body: dict) -> JSONResponse:
    return JSONResponse(body, status_code=body["status"], media_type="application/problem+json")


def create_app(
    read_model: KpiReadModel, poll_interval: float = 120, metrics: PrometheusMetrics | None = None
) -> FastAPI:
    """The first load runs before the app accepts requests; a failing one does not stop it."""
    # shortcut: one registry per uvicorn worker, so a scrape sees one of them. They all poll the same
    # marker, so the values agree within a poll interval; use prometheus multiprocess mode to merge them.
    metrics = metrics or PrometheusMetrics(API_SPECS)
    service = KpiService(read_model, metrics)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        with service.running(poll_interval):
            yield

    app = FastAPI(title="Retail KPIs API", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        return _problem(invalid_request(error.errors()))

    async def _business_error(_: Request, error: Exception) -> JSONResponse:
        return _problem(business_problem(error))

    for kind in BUSINESS_ERRORS:
        app.add_exception_handler(kind, _business_error)

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, error: HTTPException) -> JSONResponse:
        return _problem(problem(error.status_code, str(error.detail)))

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}  # liveness only: data availability is answered by the /v1 endpoints

    @app.get("/metrics", include_in_schema=False)
    async def scrape() -> Response:
        service.record_age()  # reads memory only: a scrape never needs the warehouse
        return Response(metrics.render(), media_type=metrics.content_type)

    @app.get("/v1/kpis/daily")
    async def country_daily(country: Country, from_: From, to: date):
        return responses.daily_kpis(service, country, from_, to)

    @app.get("/v1/stores/{store_code}/kpis")
    async def store_kpis(store_code: str, from_: From, to: date):
        return responses.store_kpis(service, store_code, from_, to)

    @app.get("/v1/products/top")
    async def top_products(
        country: Country,
        from_: From,
        to: date,
        limit: Annotated[int, Query(ge=1, le=MAX_TOP_LIMIT)] = DEFAULT_TOP_LIMIT,
    ):
        return responses.top_products(service, country, from_, to, limit)

    @app.get("/v1/meta/freshness")
    async def freshness():
        return responses.freshness(service)

    @app.get("/v1/stores")
    async def stores(country: Country | None = None):
        """Not in the contract: the store picker of the dashboard."""
        return responses.stores(service, country)

    return app


def read_model_from_env(query_tag: str = "retail-api") -> KpiReadModel:
    """Shared with the MCP entrypoint: both serve the same gold aggregates."""
    # Imported here so that importing this module (and the tests of create_app) does not load the driver.
    from retail.infrastructure.snowflake.connection import connect
    from retail.infrastructure.snowflake.kpi_reader import SnowflakeKpiReadModel

    settings = SnowflakeSettings.from_env()
    return SnowflakeKpiReadModel(lambda: connect(settings, schema="GOLD", query_tag=query_tag))


def app_from_env() -> FastAPI:
    return create_app(read_model_from_env())


def run(_: argparse.Namespace) -> int:
    uvicorn.run(
        "retail.entrypoints.api:app_from_env", factory=True, host="0.0.0.0", port=5000, workers=WORKERS
    )
    return 0
