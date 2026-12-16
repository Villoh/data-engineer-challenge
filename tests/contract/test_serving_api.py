"""Every response is validated against the schemas of contracts/serving-api.yaml."""

import inspect
import time
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft4Validator, FormatChecker

from retail.presentation.api import create_app
from tests.application.kpis.fake_read_model import D1, LOADED_AT, FakeKpiReadModel, model_day, store_day

SPEC = yaml.safe_load((Path(__file__).parents[2] / "contracts" / "serving-api.yaml").read_text())
STORE = "/v1/stores/{store_code}/kpis"
DAILY, TOP, FRESHNESS = "/v1/kpis/daily", "/v1/products/top", "/v1/meta/freshness"
PERIOD = "from=2026-10-01&to=2026-10-04"


def resolve(node):
    while "$ref" in node:
        target = SPEC
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part.replace("~1", "/")]
        node = target
    return node


def as_json_schema(node):
    """OpenAPI 3.0 `nullable` is not JSON Schema: turn it into a type union."""
    if isinstance(node, list):
        return [as_json_schema(n) for n in node]
    if not isinstance(node, dict):
        return node
    out = {k: as_json_schema(v) for k, v in node.items() if k != "nullable"}
    if node.get("nullable"):
        out["type"] = [node["type"], "null"]
    return out


def assert_conforms(response, path, status):
    documented = resolve(SPEC["paths"][path]["get"]["responses"][str(status)])
    assert response.status_code == status, response.text
    media_type, media = next(iter(documented["content"].items()))
    assert response.headers["content-type"].startswith(media_type)
    root = {"$ref": "#/components/schemas/_", "components": as_json_schema(SPEC["components"])}
    root["components"]["schemas"]["_"] = as_json_schema(resolve(media["schema"]))
    Draft4Validator(root, format_checker=FormatChecker()).validate(response.json())
    return response.json()


@pytest.fixture
def client():
    with TestClient(create_app(FakeKpiReadModel(), poll_interval=60)) as client:
        yield client


class TestResponsesFollowTheContract:
    def test_country_daily(self, client):
        body = assert_conforms(client.get(f"{DAILY}?country=ES&{PERIOD}"), DAILY, 200)

        assert (body["country"], body["currency"], body["from"], body["to"]) == (
            "ES",
            "EUR",
            "2026-10-01",
            "2026-10-04",
        )
        assert [d["date"] for d in body["days"]] == ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04"]
        assert body["days"][0] == {
            "date": "2026-10-01", "has_data": True, "tickets": 4, "sales_units": 7,
            "sales_net_eur": 130.0, "returns_net_eur": 10.0,
        }  # fmt: skip
        assert body["totals"] == {
            "tickets": 6,
            "sales_units": 11,
            "sales_net_eur": 180.5,
            "returns_net_eur": 10.0,
        }

    def test_days_without_activity_are_padded_with_zeros(self, client):
        body = assert_conforms(client.get(f"{DAILY}?country=ES&{PERIOD}"), DAILY, 200)

        assert body["days"][2] == {
            "date": "2026-10-03", "has_data": False, "tickets": 0, "sales_units": 0,
            "sales_net_eur": 0, "returns_net_eur": 0,
        }  # fmt: skip

    def test_store_kpis(self, client):
        body = assert_conforms(client.get(f"/v1/stores/GB-LON-001/kpis?{PERIOD}"), STORE, 200)

        assert (body["store_code"], body["country_code"], body["currency"], body["region"]) == (
            "GB-LON-001", "GB", "GBP", "UK",
        )  # fmt: skip
        assert body["days"][0]["sales_net_local"] == 200.0
        assert body["days"][0]["sales_net_eur"] == 230.0
        assert body["totals"]["returns_rate"] == 0.3333

    def test_returns_rate_is_null_without_sales(self, client):
        body = assert_conforms(
            client.get("/v1/stores/ES-BCN-001/kpis?from=2026-10-03&to=2026-10-04"), STORE, 200
        )

        assert body["totals"]["returns_rate"] is None

    def test_top_products(self, client):
        body = assert_conforms(client.get(f"{TOP}?country=ES&{PERIOD}&limit=2"), TOP, 200)

        assert body["items"] == [
            {
                "rank": 1,
                "model_code": "M1",
                "model_name": "Camisa",
                "family": "CAMISAS",
                "units": 8,
                "sales_net_eur": 160.0,
            },
            {
                "rank": 2,
                "model_code": "M2",
                "model_name": "Abrigo",
                "family": "ABRIGOS",
                "units": 2,
                "sales_net_eur": 160.0,
            },
        ]

    def test_top_products_default_limit_is_ten(self):
        rows = [model_day("ES", f"M{i:02d}", D1, 1, "1.00") for i in range(12)]
        with TestClient(create_app(FakeKpiReadModel(model_days=rows), poll_interval=60)) as client:
            body = assert_conforms(client.get(f"{TOP}?country=ES&{PERIOD}"), TOP, 200)

        assert len(body["items"]) == 10

    def test_freshness(self, client):
        body = assert_conforms(client.get(FRESHNESS), FRESHNESS, 200)

        assert body["last_business_date"] == "2026-10-02"
        assert datetime.fromisoformat(body["loaded_at"]) == LOADED_AT

    def test_92_days_are_accepted(self, client):
        end = D1 + timedelta(days=91)
        body = assert_conforms(client.get(f"{DAILY}?country=ES&from=2026-10-01&to={end}"), DAILY, 200)

        assert len(body["days"]) == 92

    def test_money_has_at_most_two_decimals_without_float_artefacts(self):
        rows = [
            store_day("ES-MAD-001", D1 + timedelta(days=i), tickets=1, sales_net_eur=Decimal("0.10"))
            for i in range(3)
        ]
        with TestClient(create_app(FakeKpiReadModel(store_days=rows), poll_interval=60)) as client:
            raw = client.get(f"{DAILY}?country=ES&from=2026-10-01&to=2026-10-03").json(parse_float=Decimal)

        assert raw["totals"]["sales_net_eur"] == Decimal("0.30")
        assert raw["totals"]["sales_net_eur"].as_tuple().exponent >= -2


class TestBadRequests:
    @pytest.mark.parametrize(
        "query",
        [
            f"{PERIOD}",  # missing country
            "country=ES&to=2026-10-04",  # missing from
            "country=ES&from=2026-10-01",  # missing to
            "country=ES&from=2026-13-40&to=2026-10-04",  # not a date
            "country=ES&from=20261001&to=2026-10-04",  # not YYYY-MM-DD
            "country=ES&from=2026-10-01&to=yesterday",
            f"country=XX&{PERIOD}",  # unknown country
            f"country=es&{PERIOD}",  # the enum is case sensitive
            "country=ES&from=2026-10-04&to=2026-10-01",  # from after to
            "country=ES&from=2026-10-01&to=2027-01-01",  # more than 92 days
        ],
    )
    def test_country_daily(self, client, query):
        body = assert_conforms(client.get(f"{DAILY}?{query}"), DAILY, 400)

        assert body["status"] == 400

    @pytest.mark.parametrize("limit", ["0", "51", "-1", "ten", ""])
    def test_top_products_limit_out_of_range(self, client, limit):
        assert_conforms(client.get(f"{TOP}?country=ES&{PERIOD}&limit={limit}"), TOP, 400)

    def test_top_products_period_and_country(self, client):
        assert_conforms(client.get(f"{TOP}?country=ES&from=2026-10-04&to=2026-10-01"), TOP, 400)
        assert_conforms(client.get(f"{TOP}?country=XX&{PERIOD}"), TOP, 400)

    @pytest.mark.parametrize("query", ["from=2026-10-01", "from=2026-10-04&to=2026-10-01", "from=oct&to=nov"])
    def test_store_kpis(self, client, query):
        assert_conforms(client.get(f"/v1/stores/ES-MAD-001/kpis?{query}"), STORE, 400)

    def test_bad_params_win_over_an_unknown_store(self, client):
        assert_conforms(client.get("/v1/stores/ES-NOPE-999/kpis?from=2026-10-04&to=2026-10-01"), STORE, 400)


class TestNotFound:
    def test_unknown_store(self, client):
        body = assert_conforms(client.get(f"/v1/stores/ES-NOPE-999/kpis?{PERIOD}"), STORE, 404)

        assert body["status"] == 404

    def test_unknown_route_is_also_a_problem(self, client):
        response = client.get("/v1/nope")

        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")


class TestStoreList:
    """Extra endpoint for the dashboard, not part of the contract."""

    def test_all_stores_sorted_by_code(self, client):
        response = client.get("/v1/stores")

        assert response.status_code == 200
        assert response.json() == {
            "stores": [
                {
                    "store_code": "ES-BCN-001",
                    "country_code": "ES",
                    "currency": "EUR",
                    "region": "IBERIA-ESTE",
                },
                {
                    "store_code": "ES-MAD-001",
                    "country_code": "ES",
                    "currency": "EUR",
                    "region": "IBERIA-CENTRO",
                },
                {"store_code": "GB-LON-001", "country_code": "GB", "currency": "GBP", "region": "UK"},
            ]
        }

    def test_filtered_by_country(self, client):
        assert [s["store_code"] for s in client.get("/v1/stores?country=GB").json()["stores"]] == [
            "GB-LON-001"
        ]

    def test_unknown_country_is_a_bad_request(self, client):
        response = client.get("/v1/stores?country=XX")

        assert response.status_code == 400
        assert response.headers["content-type"].startswith("application/problem+json")


class TestOperations:
    def test_health_is_ok_and_not_part_of_the_openapi(self, client):
        assert client.get("/health").status_code == 200
        assert "/health" not in SPEC["paths"]
        assert "/health" not in client.get("/openapi.json").json()["paths"]

    def test_freshness_is_unavailable_until_something_is_loaded(self):
        with TestClient(create_app(FakeKpiReadModel(loaded_at=None), poll_interval=60)) as client:
            response = client.get(FRESHNESS)

            assert response.status_code == 503
            assert response.headers["content-type"].startswith("application/problem+json")
            assert client.get("/health").status_code == 200

    def test_serves_new_data_after_a_reload(self):
        read_model = FakeKpiReadModel()
        with TestClient(create_app(read_model, poll_interval=0.01)) as client:
            read_model.replace([store_day("ES-MAD-001", D1, tickets=7)], LOADED_AT + timedelta(hours=1))
            url = f"{DAILY}?country=ES&from=2026-10-01&to=2026-10-01"

            deadline = time.monotonic() + 5
            while client.get(url).json()["totals"]["tickets"] != 7 and time.monotonic() < deadline:
                time.sleep(0.01)

            assert client.get(url).json()["totals"]["tickets"] == 7

    def test_poll_interval_defaults_to_30_seconds(self):
        assert inspect.signature(create_app).parameters["poll_interval"].default == 30


class TestFirstLoadFailed:
    """`make api` may run before deploy or before any data: start anyway, never answer zeros."""

    @pytest.fixture
    def read_model(self):
        read_model = FakeKpiReadModel()
        read_model.error = ConnectionError("object does not exist")
        return read_model

    @pytest.mark.parametrize(
        "url",
        [
            f"{DAILY}?country=ES&{PERIOD}",
            f"/v1/stores/ES-MAD-001/kpis?{PERIOD}",
            f"{TOP}?country=ES&{PERIOD}",
            FRESHNESS,
            "/v1/stores",
        ],
    )
    def test_starts_and_answers_503_problem(self, read_model, url):
        with TestClient(create_app(read_model, poll_interval=60)) as client:
            assert client.get("/health").status_code == 200

            response = client.get(url)

        assert response.status_code == 503
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["status"] == 503
        assert "read model unavailable" in response.json()["title"].lower()

    def test_bad_params_are_still_a_bad_request(self, read_model):
        with TestClient(create_app(read_model, poll_interval=60)) as client:
            assert client.get(f"{DAILY}?country=XX&{PERIOD}").status_code == 400

    def test_the_poller_recovers_once_the_warehouse_answers(self, read_model):
        with TestClient(create_app(read_model, poll_interval=0.01)) as client:
            read_model.error = None
            url = f"{DAILY}?country=ES&{PERIOD}"

            deadline = time.monotonic() + 5
            while client.get(url).status_code != 200 and time.monotonic() < deadline:
                time.sleep(0.01)

            assert client.get(url).status_code == 200

    def test_an_empty_warehouse_answers_zero_padded_200(self):
        with TestClient(create_app(FakeKpiReadModel(loaded_at=None), poll_interval=60)) as client:
            body = assert_conforms(client.get(f"{DAILY}?country=ES&{PERIOD}"), DAILY, 200)

        assert [d["has_data"] for d in body["days"]] == [False] * 4
