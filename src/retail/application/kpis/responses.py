"""Response bodies of the KPI queries, shared by every entrypoint (HTTP API, MCP) so they cannot drift."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Any, Literal

from retail.application.kpis.errors import ReadModelUnavailable
from retail.application.kpis.service import KpiService

Country = Literal["ES", "FR", "MX", "PT", "GB"]  # the enum of the contract, not a data assumption
DEFAULT_TOP_LIMIT, MAX_TOP_LIMIT = 10, 50


def daily_kpis(service: KpiService, country: Country, start: date, end: date) -> dict[str, Any]:
    result = service.country_daily(country, start, end)
    return {
        "country": country,
        "currency": "EUR",
        "from": start,
        "to": end,
        "days": result.days,
        "totals": result.totals,
    }


def store_kpis(service: KpiService, store_code: str, start: date, end: date) -> dict[str, Any]:
    result = service.store_kpis(store_code, start, end)
    return {**asdict(result.store), "from": start, "to": end, "days": result.days, "totals": result.totals}


def top_products(
    service: KpiService, country: Country, start: date, end: date, limit: int = DEFAULT_TOP_LIMIT
) -> dict[str, Any]:
    return {
        "country": country,
        "from": start,
        "to": end,
        "items": service.top_products(country, start, end, limit),
    }


def freshness(service: KpiService) -> Any:
    result = service.freshness()
    if result is None:
        raise ReadModelUnavailable("nothing has been loaded into the warehouse yet")
    return result


def stores(service: KpiService, country: Country | None = None) -> dict[str, Any]:
    return {"stores": service.stores(country)}
