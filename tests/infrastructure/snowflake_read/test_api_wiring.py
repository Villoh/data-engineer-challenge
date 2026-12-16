"""`python -m retail api` builds its read model from the environment."""

from datetime import UTC, date, datetime

import pytest
import snowflake.connector
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from retail.config import ConfigError
from retail.presentation.api import app_from_env
from tests.infrastructure.snowflake_read.fake_snowflake import FakeDatabase

ENV = {
    "SNOWFLAKE_ACCOUNT": "acme-xy123",
    "SNOWFLAKE_USER": "RETAIL",
    "SNOWFLAKE_ROLE": "RETAIL_ROLE",
    "SNOWFLAKE_WAREHOUSE": "RETAIL_WH",
    "SNOWFLAKE_DATABASE": "RETAIL_DB",
}


@pytest.fixture
def warehouse(monkeypatch, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "key.p8"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("SNOWFLAKE_PRIVATE_KEY_PATH", str(path))
    db = FakeDatabase(
        {
            "PIPELINE_RUNS": [(date(2026, 10, 4), datetime(2026, 10, 5, 6, tzinfo=UTC))],
            "V_STORE_CURRENT": [("ES-MAD-001", "ES", "EUR", "IBERIA-CENTRO")],
            "AGG_STORE_DAY": [
                ("ES-MAD-001", date(2026, 10, 4), 2, 3, 30, 30, 0, 0, 0),
            ],
            "AGG_MODEL_COUNTRY_DAY": [],
        }
    )
    db.connect_kwargs = []
    monkeypatch.setattr(
        snowflake.connector, "connect", lambda **kwargs: db.connect_kwargs.append(kwargs) or db.connect()
    )
    return db


def test_serves_the_warehouse_through_the_real_adapter(warehouse):
    with TestClient(app_from_env()) as client:
        stores = client.get("/v1/stores").json()
        daily = client.get("/v1/kpis/daily?country=ES&from=2026-10-04&to=2026-10-04").json()
        freshness = client.get("/v1/meta/freshness").json()

    assert [s["store_code"] for s in stores["stores"]] == ["ES-MAD-001"]
    assert daily["totals"]["tickets"] == 2
    assert freshness["last_business_date"] == "2026-10-04"
    assert {(kw["schema"], kw["session_parameters"]["QUERY_TAG"]) for kw in warehouse.connect_kwargs} == {
        ("GOLD", "retail-api")
    }


def test_missing_snowflake_settings_fail_clearly_at_startup(monkeypatch):
    monkeypatch.delenv("SNOWFLAKE_ACCOUNT", raising=False)

    with pytest.raises(ConfigError, match="SNOWFLAKE_ACCOUNT"):
        app_from_env()
