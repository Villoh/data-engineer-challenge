import pytest
import snowflake.connector
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from retail.adapters.snowflake.read import connect, load_private_key_der
from retail.config import SnowflakeSettings

PASSPHRASE = "correct horse"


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


def public_der(private_key):
    return private_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


class TestPrivateKey:
    def test_pem_without_passphrase_becomes_der_pkcs8(self, tmp_path, key):
        der = load_private_key_der(write_pem(tmp_path / "k.p8", key), None)

        assert public_der(serialization.load_der_private_key(der, password=None)) == public_der(key)

    def test_encrypted_pem_with_passphrase(self, tmp_path, key):
        der = load_private_key_der(write_pem(tmp_path / "k.p8", key, PASSPHRASE), PASSPHRASE)

        assert public_der(serialization.load_der_private_key(der, password=None)) == public_der(key)

    def test_wrong_passphrase_fails(self, tmp_path, key):
        path = write_pem(tmp_path / "k.p8", key, PASSPHRASE)

        with pytest.raises(ValueError):
            load_private_key_der(path, "wrong")

    def test_missing_file_fails_clearly(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load_private_key_der(str(tmp_path / "absent.p8"), None)


class TestConnect:
    @pytest.fixture
    def captured(self, monkeypatch):
        calls = []
        monkeypatch.setattr(snowflake.connector, "connect", lambda **kwargs: calls.append(kwargs) or "conn")
        return calls

    def test_key_pair_auth_on_the_gold_schema_with_a_query_tag(self, tmp_path, key, captured):
        path = write_pem(tmp_path / "k.p8", key)

        assert connect(settings(path)) == "conn"

        (kwargs,) = captured
        assert public_der(
            serialization.load_der_private_key(kwargs.pop("private_key"), password=None)
        ) == public_der(key)
        assert kwargs == {
            "account": "acme-xy123",
            "user": "RETAIL",
            "role": "RETAIL_ROLE",
            "warehouse": "RETAIL_WH",
            "database": "RETAIL_DB",
            "schema": "GOLD",
            "session_parameters": {"QUERY_TAG": "retail-api"},
        }

    def test_schema_takes_the_prefix(self, tmp_path, key, captured):
        connect(settings(write_pem(tmp_path / "k.p8", key), prefix="API_"))

        assert captured[0]["schema"] == "API_GOLD"

    def test_passphrase_is_used(self, tmp_path, key, captured):
        connect(settings(write_pem(tmp_path / "k.p8", key, PASSPHRASE), passphrase=PASSPHRASE))

        assert "private_key" in captured[0]
