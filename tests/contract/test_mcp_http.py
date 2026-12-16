"""The HTTP face of the MCP server: the fixed endpoint, the health probe and the Origin/Host checks."""

import pytest
from retail.entrypoints.mcp import PORT, create_app
from starlette.testclient import TestClient

from tests.application.kpis.fake_read_model import FakeKpiReadModel

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


@pytest.fixture
def client():
    with TestClient(create_app(FakeKpiReadModel(), poll_interval=60), base_url="http://localhost:7000") as c:
        yield c


def post(client, **headers):
    return client.post("/mcp", json=LIST_TOOLS, headers={**HEADERS, **headers})


def test_the_port_and_the_path_are_fixed_by_the_statement():
    assert PORT == 7000


def test_the_endpoint_answers_tools_list(client):
    response = post(client)

    assert response.status_code == 200
    assert "get_daily_kpis" in response.text


def test_health_is_outside_the_protocol(client):
    response = client.get("/health")

    assert response.status_code == 200 and response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "origin",
    [None, "http://localhost:7000", "http://127.0.0.1:7000", "http://[::1]:7000", "http://localhost:3000"],
)
def test_clients_without_an_origin_and_local_origins_work(client, origin):
    headers = {} if origin is None else {"Origin": origin}

    assert post(client, **headers).status_code == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "https://localhost.evil.example", "null"])
def test_a_foreign_browser_origin_is_refused(client, origin):
    assert post(client, Origin=origin).status_code == 403


@pytest.mark.parametrize("host", ["127.0.0.1:7000", "[::1]:7000"])
def test_loopback_hosts_work(client, host):
    assert post(client, Host=host).status_code == 200


def test_a_rebound_host_name_is_refused(client):
    assert post(client, Host="evil.example:7000").status_code == 421


def test_an_unknown_path_is_a_404_not_a_stack_trace(client):
    response = client.get("/nope")

    assert response.status_code == 404
    assert "Traceback" not in response.text
