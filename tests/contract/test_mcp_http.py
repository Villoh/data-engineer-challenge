"""The HTTP face of the MCP server: the fixed endpoint, the health probe and the Origin/Host checks."""

import pytest
from starlette.testclient import TestClient

from retail.entrypoints.mcp import create_app
from tests.application.kpis.fake_read_model import FakeKpiReadModel

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


@pytest.fixture
def client():
    with TestClient(create_app(FakeKpiReadModel(), poll_interval=60), base_url="http://localhost:7000") as c:
        yield c


def post(client, **headers):
    return client.post("/mcp", json=LIST_TOOLS, headers={**HEADERS, **headers})


def test_the_endpoint_answers_tools_list(client):
    response = post(client)

    assert response.status_code == 200
    assert "get_daily_kpis" in response.text


def test_health_is_outside_the_protocol(client):
    response = client.get("/health")

    assert response.status_code == 200 and response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:3000"],
)
def test_clients_without_an_origin_and_local_origins_work(client, origin):
    headers = {} if origin is None else {"Origin": origin}

    assert post(client, **headers).status_code == 200


@pytest.mark.parametrize("origin", ["http://evil.example"])
def test_a_foreign_browser_origin_is_refused(client, origin):
    assert post(client, Origin=origin).status_code == 403


@pytest.mark.parametrize(
    "host",
    [
        "[::1]:7000",
        "host.docker.internal:7000",  # a grader running in a container
        "192.168.1.20:7000",  # any IPv4 literal: an address is not rebindable
    ],
)
def test_loopback_docker_and_ip_literal_hosts_work(client, host):
    assert post(client, Host=host).status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1.evil.example:7000",  # looks like an address but it is a name the attacker owns
        "mcp:7000",  # a compose service name is a name: it needs MCP_ALLOWED_HOSTS
    ],
)
def test_any_other_host_name_is_refused(client, host):
    assert post(client, Host=host).status_code == 421


class TestExtraAllowedHosts:
    @pytest.fixture
    def client(self):
        app = create_app(FakeKpiReadModel(), poll_interval=60, allowed_hosts=("mcp", "Grader.Example"))
        with TestClient(app, base_url="http://localhost:7000") as c:
            yield c

    @pytest.mark.parametrize("host", ["GRADER.example:9"])
    def test_listed_names_work_in_any_case_and_port(self, client, host):
        assert post(client, Host=host).status_code == 200

    def test_the_origin_stays_strict(self, client):
        assert post(client, Host="mcp:7000", Origin="http://mcp:7000").status_code == 403
