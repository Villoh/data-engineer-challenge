import pytest
import snowflake.connector
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from retail.config import SnowflakeSettings
from retail.infrastructure.snowflake.connection import connect


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def write_pem(path, key, passphrase=None):
    encryption = (
        serialization.BestAvailableEncryption(passphrase.encode())
        if passphrase
        else serialization.NoEncryption()
    )
    path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption)
    )
    return str(path)


def settings(key_path, passphrase=None, prefix=""):
    return SnowflakeSettings(
        account="acme-xy123",
        user="RETAIL",
        private_key_path=key_path,
        private_key_passphrase=passphrase,
        role="RETAIL_ROLE",
        warehouse="RETAIL_WH",
        database="RETAIL_DB",
        schema_prefix=prefix,
    )


class TestConnect:
    @pytest.fixture
    def captured(self, monkeypatch):
        calls = []
        monkeypatch.setattr(snowflake.connector, "connect", lambda **kwargs: calls.append(kwargs) or "conn")
        return calls

    def test_key_pair_auth_on_the_given_layer_with_a_query_tag(self, tmp_path, key, captured):
        path = write_pem(tmp_path / "k.p8", key)

        assert connect(settings(path), schema="GOLD", query_tag="retail-api") == "conn"

        (kwargs,) = captured
        assert kwargs == {
            "account": "acme-xy123",
            "user": "RETAIL",
            "private_key_file": path,
            "private_key_password": None,
            "role": "RETAIL_ROLE",
            "warehouse": "RETAIL_WH",
            "database": "RETAIL_DB",
            "schema": "GOLD",
            "session_parameters": {"QUERY_TAG": "retail-api"},
            # Server-side binding: executemany sends a batch as one staged file instead of inlined values.
            "paramstyle": "qmark",
        }
