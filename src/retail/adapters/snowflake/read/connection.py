from __future__ import annotations

from pathlib import Path

import snowflake.connector
from cryptography.hazmat.primitives import serialization

from retail.config import SnowflakeSettings


def load_private_key_der(path: str, passphrase: str | None) -> bytes:
    """The Snowflake driver takes the key as unencrypted DER PKCS8."""
    key = serialization.load_pem_private_key(
        Path(path).read_bytes(), password=passphrase.encode() if passphrase else None
    )
    return key.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def connect(settings: SnowflakeSettings) -> snowflake.connector.SnowflakeConnection:
    return snowflake.connector.connect(
        account=settings.account,
        user=settings.user,
        private_key=load_private_key_der(settings.private_key_path, settings.private_key_passphrase),
        role=settings.role,
        warehouse=settings.warehouse,
        database=settings.database,
        schema=f"{settings.schema_prefix}GOLD",
        session_parameters={"QUERY_TAG": "retail-api"},
    )
