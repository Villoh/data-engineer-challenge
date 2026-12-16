"""The MCP tools return the same JSON as their API endpoint, for the same snapshot and the same mistakes."""

import asyncio
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft4Validator, FormatChecker
from mcp import Client

from retail.application.kpis import KpiService
from retail.entrypoints.api import create_app
from retail.entrypoints.mcp import build_server
from tests.application.kpis.fake_read_model import D1, FakeKpiReadModel, model_day
from tests.contract.test_serving_api import SPEC, as_json_schema, resolve

DAILY, STORE, TOP, FRESHNESS = (
    "/v1/kpis/daily",
    "/v1/stores/{store_code}/kpis",
    "/v1/products/top",
    "/v1/meta/freshness",
)
PERIOD = {"date_from": "2026-10-01", "date_to": "2026-10-04"}
FIVE_TOOLS = {"get_daily_kpis", "get_store_kpis", "get_top_products", "get_freshness", "list_stores"}


def call_tool(server, name, arguments):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(run())


def api_get(client, tool, arguments):
    """The endpoint a tool is documented to be equivalent to, called with the same arguments."""
    args = dict(arguments)
    query = {{"date_from": "from", "date_to": "to"}.get(k, k): v for k, v in args.items()}
    if tool == "get_store_kpis":
        return client.get(f"/v1/stores/{query.pop('store_code')}/kpis", params=query)
    path = {
        "get_daily_kpis": DAILY,
        "get_top_products": TOP,
        "get_freshness": FRESHNESS,
        "list_stores": "/v1/stores",
    }[tool]
    return client.get(path, params=query)


def as_tool_detail(detail):
    """The API names the place of an argument ("query.from"); a tool names the argument ("date_from")."""
    for api_name, tool_name in ("query.from", "date_from"), ("query.to", "date_to"), ("query.", ""):
        detail = detail.replace(api_name, tool_name)
    return detail


def conforms(body, path, status):
    documented = resolve(SPEC["paths"][path]["get"]["responses"][str(status)])
    _, media = next(iter(documented["content"].items()))
    root = {"$ref": "#/components/schemas/_", "components": as_json_schema(SPEC["components"])}
    root["components"]["schemas"]["_"] = as_json_schema(resolve(media["schema"]))
    Draft4Validator(root, format_checker=FormatChecker()).validate(body)


def parsed(result):
    """Both channels of a tool result carry the same JSON: the text block and the structured content."""
    assert len(result.content) == 1
    assert json.loads(result.content[0].text) == result.structured_content
    return result.structured_content


@pytest.fixture
def read_model():
    return FakeKpiReadModel(
        model_days=[model_day("ES", f"M{i:02d}", D1, i + 1, f"{i + 1}.00") for i in range(12)]
        + [model_day("GB", "M00", D1, 3, "9.00")]
    )


@pytest.fixture
def api(read_model):
    with TestClient(create_app(read_model, poll_interval=60)) as client:
        yield client


@pytest.fixture
def server(read_model):
    service = KpiService(read_model)
    service.try_refresh()
    return build_server(service)


SUCCESS = [
    ("get_daily_kpis", {"country": "ES", **PERIOD}, DAILY),  # includes days without data
    ("get_daily_kpis", {"country": "GB", **PERIOD}, DAILY),
    ("get_daily_kpis", {"country": "FR", **PERIOD}, DAILY),  # a country with no data at all
    ("get_daily_kpis", {"country": "MX", "date_from": "2026-10-03", "date_to": "2026-10-03"}, DAILY),
    ("get_store_kpis", {"store_code": "GB-LON-001", **PERIOD}, STORE),
    (
        "get_store_kpis",
        {"store_code": "ES-BCN-001", "date_from": "2026-10-03", "date_to": "2026-10-04"},
        STORE,
    ),
    ("get_top_products", {"country": "ES", **PERIOD, "limit": 2}, TOP),
    ("get_top_products", {"country": "ES", **PERIOD}, TOP),  # the default limit
    ("get_top_products", {"country": "ES", **PERIOD, "limit": 1}, TOP),
    ("get_top_products", {"country": "ES", **PERIOD, "limit": 50}, TOP),
    ("get_top_products", {"country": "PT", **PERIOD}, TOP),  # no data: empty items
    ("get_freshness", {}, FRESHNESS),
    ("list_stores", {}, "/v1/stores"),
    ("list_stores", {"country": "GB"}, "/v1/stores"),
]


@pytest.mark.parametrize(("tool", "arguments", "path"), SUCCESS)
def test_same_json_as_the_api(api, server, tool, arguments, path):
    result = call_tool(server, tool, arguments)
    expected = api_get(api, tool, arguments)

    assert expected.status_code == 200 and not result.is_error
    assert parsed(result) == expected.json()
    if path in SPEC["paths"]:
        conforms(parsed(result), path, 200)


def test_the_default_limit_is_ten(server):
    assert len(parsed(call_tool(server, "get_top_products", {"country": "ES", **PERIOD}))["items"]) == 10


def test_92_days_are_accepted(api, server):
    args = {"country": "ES", "date_from": "2026-10-01", "date_to": str(D1 + timedelta(days=91))}

    assert parsed(call_tool(server, "get_daily_kpis", args)) == api_get(api, "get_daily_kpis", args).json()


# (tool, arguments, expected status): each one is also an error of the API, with the same problem.
FAILURES = [
    ("get_daily_kpis", {"country": "XX", **PERIOD}, 400),  # unknown country
    ("get_daily_kpis", {"country": "es", **PERIOD}, 400),  # the enum is case sensitive
    ("get_daily_kpis", {**PERIOD}, 400),  # missing country
    ("get_daily_kpis", {"country": "ES", "date_from": "2026-10-01"}, 400),  # missing date_to
    ("get_daily_kpis", {"country": "ES", "date_from": "2026-13-40", "date_to": "2026-10-04"}, 400),
    ("get_daily_kpis", {"country": "ES", "date_from": "20261001", "date_to": "2026-10-04"}, 400),
    ("get_daily_kpis", {"country": "ES", "date_from": "2026-10-01", "date_to": "yesterday"}, 400),
    ("get_daily_kpis", {"country": "ES", "date_from": "2026-10-04", "date_to": "2026-10-01"}, 400),
    ("get_daily_kpis", {"country": "ES", "date_from": "2026-10-01", "date_to": "2027-01-01"}, 400),
    ("get_store_kpis", {"store_code": "ES-NOPE-999", **PERIOD}, 404),
    (
        "get_store_kpis",
        {"store_code": "ES-NOPE-999", "date_from": "2026-10-04", "date_to": "2026-10-01"},
        400,
    ),
    ("get_store_kpis", {"store_code": "ES-MAD-001", "date_from": "oct", "date_to": "nov"}, 400),
    ("get_top_products", {"country": "ES", **PERIOD, "limit": 0}, 400),
    ("get_top_products", {"country": "ES", **PERIOD, "limit": 51}, 400),
    ("get_top_products", {"country": "ES", **PERIOD, "limit": -1}, 400),
    ("get_top_products", {"country": "ES", **PERIOD, "limit": "ten"}, 400),
    ("get_top_products", {"country": "XX", **PERIOD}, 400),
    ("get_top_products", {"country": "ES", "date_from": "2026-10-04", "date_to": "2026-10-01"}, 400),
    ("list_stores", {"country": "XX"}, 400),
]


@pytest.mark.parametrize(("tool", "arguments", "status"), FAILURES)
def test_same_problem_as_the_api(api, server, tool, arguments, status):
    result = call_tool(server, tool, arguments)
    expected = api_get(api, tool, arguments)

    assert expected.status_code == status
    assert result.is_error
    problem = parsed(result)
    assert (problem["type"], problem["title"], problem["status"]) == (
        expected.json()["type"],
        expected.json()["title"],
        status,
    )
    assert problem["detail"] == as_tool_detail(expected.json()["detail"])
    if tool in ("get_daily_kpis", "get_store_kpis", "get_top_products"):
        path = {"get_daily_kpis": DAILY, "get_store_kpis": STORE, "get_top_products": TOP}[tool]
        conforms(problem, path, status)


class TestReadModelUnavailable:
    """Nothing loaded yet: a 503 problem for every query, never zeros (same as the API)."""

    @pytest.fixture
    def broken(self):
        read_model = FakeKpiReadModel()
        read_model.error = ConnectionError("object does not exist")
        return read_model

    @pytest.mark.parametrize(
        ("tool", "arguments"),
        [
            ("get_daily_kpis", {"country": "ES", **PERIOD}),
            ("get_store_kpis", {"store_code": "ES-MAD-001", **PERIOD}),
            ("get_top_products", {"country": "ES", **PERIOD}),
            ("get_freshness", {}),
            ("list_stores", {}),
        ],
    )
    def test_503_like_the_api(self, broken, tool, arguments):
        service = KpiService(broken)
        service.try_refresh()
        with TestClient(create_app(broken, poll_interval=60)) as client:
            expected = api_get(client, tool, arguments)
        result = call_tool(build_server(service), tool, arguments)

        assert expected.status_code == 503
        assert result.is_error
        assert parsed(result) == expected.json()

    def test_bad_arguments_are_still_a_400(self, broken):
        service = KpiService(broken)
        service.try_refresh()

        problem = parsed(call_tool(build_server(service), "get_daily_kpis", {"country": "XX", **PERIOD}))

        assert problem["status"] == 400

    def test_freshness_of_an_empty_warehouse_is_a_503_too(self):
        read_model = FakeKpiReadModel(loaded_at=None)
        service = KpiService(read_model)
        service.try_refresh()
        with TestClient(create_app(read_model, poll_interval=60)) as client:
            expected = client.get(FRESHNESS)
        result = call_tool(build_server(service), "get_freshness", {})

        assert expected.status_code == 503 and result.is_error
        assert parsed(result) == expected.json()


def test_a_missing_store_code_is_a_400_problem(server):
    result = call_tool(server, "get_store_kpis", PERIOD)

    assert result.is_error
    assert parsed(result)["status"] == 400
    assert parsed(result)["detail"] == "store_code: Field required"


def test_a_crash_never_leaks_a_stack_trace(read_model):
    service = KpiService(read_model)
    service.try_refresh()

    def boom(*_):
        raise RuntimeError("secret internals")

    service.country_daily = boom
    result = call_tool(build_server(service), "get_daily_kpis", {"country": "ES", **PERIOD})

    assert result.is_error
    text = result.content[0].text
    assert "secret internals" not in text and "Traceback" not in text


def test_tools_never_query_the_read_model(read_model):
    """They are served from the snapshot, which only a refresh reloads."""
    service = KpiService(read_model)
    service.try_refresh()
    server = build_server(service)
    reads = read_model.snapshot_reads
    args = {"country": "ES", "date_from": "2026-10-01", "date_to": "2026-10-01"}

    for _ in range(3):
        call_tool(server, "get_daily_kpis", args)

    assert read_model.snapshot_reads == reads


class TestToolCatalogue:
    @pytest.fixture
    def tools(self, server):
        async def run():
            async with Client(server) as client:
                return (await client.list_tools()).tools

        return {t.name: t for t in asyncio.run(run())}

    def test_the_four_required_tools_and_the_store_list_only(self, tools):
        assert set(tools) == FIVE_TOOLS

    @pytest.mark.parametrize(
        ("name", "required", "optional"),
        [
            ("get_daily_kpis", {"country", "date_from", "date_to"}, set()),
            ("get_store_kpis", {"store_code", "date_from", "date_to"}, set()),
            ("get_top_products", {"country", "date_from", "date_to"}, {"limit"}),
            ("get_freshness", set(), set()),
            ("list_stores", set(), {"country"}),
        ],
    )
    def test_input_schemas_require_what_they_must(self, tools, name, required, optional):
        schema = tools[name].input_schema

        assert set(schema.get("required", [])) == required
        assert set(schema["properties"]) == required | optional

    def test_arguments_are_typed_bounded_and_described(self, tools):
        contract_countries = resolve(SPEC["components"]["parameters"]["Country"])["schema"]["enum"]
        for tool in tools.values():
            assert tool.description
            assert tool.annotations and tool.annotations.read_only_hint is True
            for name, prop in tool.input_schema["properties"].items():
                assert prop.get("description"), f"{tool.name}.{name} has no description"
                if name in ("date_from", "date_to"):
                    assert prop["type"] == "string" and prop["format"] == "date"
                if name == "country":  # optional in list_stores: a union with null
                    branches = prop.get("anyOf", [prop])
                    assert [b["enum"] for b in branches if "enum" in b] == [contract_countries]
        limit = tools["get_top_products"].input_schema["properties"]["limit"]
        assert (limit["type"], limit["minimum"], limit["maximum"], limit["default"]) == ("integer", 1, 50, 10)


def test_a_resource_describes_the_data_model_and_the_money_conventions(server):
    async def run():
        async with Client(server) as client:
            resources = (await client.list_resources()).resources
            return resources, await client.read_resource(str(resources[0].uri))

    resources, content = asyncio.run(run())

    assert [str(r.uri) for r in resources] == ["retail://data-model"]
    text = content.contents[0].text
    assert "EUR" in text and "net" in text and "has_data" in text
