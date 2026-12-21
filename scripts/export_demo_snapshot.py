"""Dump the API read model to JSON for the static GitHub Pages demo (web, VITE_DEMO=1).

Run on the host with the Snowflake variables set: `uv run python scripts/export_demo_snapshot.py`.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.encoders import jsonable_encoder

from retail.application.kpis import responses
from retail.application.kpis.service import KpiService
from retail.entrypoints.api import read_model_from_env
from retail.ports.reading import KpiReadModel

WEB = Path(__file__).resolve().parents[1] / "web"
OUT = WEB / "demo-data" / "snapshot.json"
GOLDEN = (
    WEB / "src" / "api" / "demo.golden.json"
)  # what the Python service answers, to check the browser port


class _Fixed(KpiReadModel):
    def __init__(self, freshness, stores, store_days, model_days) -> None:
        self._values = freshness, stores, store_days, model_days

    def freshness(self):
        return self._values[0]

    def stores(self):
        return self._values[1]

    def store_days(self):
        return self._values[2]

    def model_days(self):
        return self._values[3]


def _golden(rm: KpiReadModel) -> list[dict]:
    """Requests of the dashboard (last 30 days, the whole range, a one-day range) with the Python answers."""
    service = KpiService(rm)
    service.refresh()
    last = rm.freshness().last_business_date
    first = min(r.business_date for r in rm.store_days())
    ranges = [
        (max(first, last - timedelta(days=29)), last),
        (max(first, last - timedelta(days=90)), last),
        (last, last),
    ]
    cases = []
    for country in sorted({s.country_code for s in rm.stores()}):
        store = min(s.store_code for s in rm.stores() if s.country_code == country)
        for start, end in ranges:
            q = {"from": start.isoformat(), "to": end.isoformat()}
            cases += [
                {
                    "path": "/v1/kpis/daily",
                    "query": {"country": country, **q},
                    "body": responses.daily_kpis(service, country, start, end),
                },
                {
                    "path": f"/v1/stores/{store}/kpis",
                    "query": q,
                    "body": responses.store_kpis(service, store, start, end),
                },
                {
                    "path": "/v1/products/top",
                    "query": {"country": country, **q, "limit": 7},
                    "body": responses.top_products(service, country, start, end, 7),
                },
            ]
    return jsonable_encoder(cases)


def _number(value: object) -> object:
    # shortcut: floats, the client sums them and rounds to cents once; a half-cent tie can differ by 0.01, upgrade to integer micros.
    if isinstance(value, Decimal):
        return float(value)
    return value.isoformat()  # type: ignore[attr-defined]


def _index(values: list[str]) -> tuple[list[str], dict[str, int]]:
    ordered = sorted(set(values))
    return ordered, {v: i for i, v in enumerate(ordered)}


def main() -> int:
    rm = read_model_from_env("retail-demo-export")
    freshness = rm.freshness()
    if freshness is None:
        print("read model is empty: nothing to export", file=sys.stderr)
        return 1
    stores = [asdict(s) for s in rm.stores()]
    store_days = rm.store_days()
    model_days = sorted(
        rm.model_days(), key=lambda r: r.business_date
    )  # the last row carries the current name
    dates, d_ix = _index(
        [r.business_date.isoformat() for r in model_days] + [r.business_date.isoformat() for r in store_days]
    )
    countries, c_ix = _index([r.country_code for r in model_days])
    codes, m_ix = _index([r.model_code for r in model_days])
    current = {r.model_code: (r.model_name, r.family) for r in model_days}
    data = {
        "freshness": asdict(freshness),
        "stores": stores,
        "dates": dates,
        "countries": countries,
        "models": [[code, *current[code]] for code in codes],
        # Columns, not rows: keys are not repeated. Store days: store, date, then the money and counts.
        "store_days": {
            "store": [r.store_code for r in store_days],
            "date": [d_ix[r.business_date.isoformat()] for r in store_days],
            "tickets": [r.tickets for r in store_days],
            "sales_units": [r.sales_units for r in store_days],
            "sales_net_local": [float(r.sales_net_local) for r in store_days],
            "sales_net_eur": [float(r.sales_net_eur) for r in store_days],
            "returns_units": [r.returns_units for r in store_days],
            "returns_net_local": [float(r.returns_net_local) for r in store_days],
            "returns_net_eur": [float(r.returns_net_eur) for r in store_days],
        },
        "model_days": {
            "country": [c_ix[r.country_code] for r in model_days],
            "model": [m_ix[r.model_code] for r in model_days],
            "date": [d_ix[r.business_date.isoformat()] for r in model_days],
            "units": [r.units for r in model_days],
            "sales_net_eur": [float(r.sales_net_eur) for r in model_days],
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, default=_number, separators=(",", ":")))
    GOLDEN.write_text(
        json.dumps(
            _golden(_Fixed(freshness, rm.stores(), store_days, model_days)), indent=0, separators=(",", ":")
        )
    )
    print(f"stores={len(stores)} store_days={len(store_days)} model_days={len(model_days)} -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
