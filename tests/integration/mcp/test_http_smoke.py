"""The real ASGI app on a random local port, driven by the SDK's streamable-HTTP client.

Not part of the default run (`make test`): `pytest -m mcp_http`. It needs no Snowflake and no docker.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import Iterator

import httpx2
import pytest
import uvicorn
from mcp import Client
from retail.entrypoints.mcp import create_app

from tests.application.kpis.fake_read_model import FakeKpiReadModel

pytestmark = pytest.mark.mcp_http


@pytest.fixture(scope="module")
def url() -> Iterator[str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(FakeKpiReadModel(), poll_interval=60), port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "the MCP app did not start"
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_initialize_list_and_call_the_four_tools_over_http(url):
    period = {"date_from": "2026-10-01", "date_to": "2026-10-04"}

    async def run():
        async with Client(f"{url}/mcp") as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            results = {
                "get_daily_kpis": await client.call_tool("get_daily_kpis", {"country": "ES", **period}),
                "get_store_kpis": await client.call_tool(
                    "get_store_kpis", {"store_code": "ES-MAD-001", **period}
                ),
                "get_top_products": await client.call_tool(
                    "get_top_products", {"country": "ES", **period, "limit": 2}
                ),
                "get_freshness": await client.call_tool("get_freshness", {}),
            }
            return tools, results

    tools, results = asyncio.run(run())

    assert {"get_daily_kpis", "get_store_kpis", "get_top_products", "get_freshness"} <= tools
    assert not any(r.is_error for r in results.values())
    assert results["get_freshness"].structured_content["last_business_date"] == "2026-10-02"
    assert results["get_daily_kpis"].structured_content["totals"]["tickets"] == 6


def test_health_over_http(url):
    assert httpx2.get(f"{url}/health").json() == {"status": "ok"}
