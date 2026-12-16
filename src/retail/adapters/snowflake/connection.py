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


def connect(
    settings: SnowflakeSettings, *, schema: str, query_tag: str
) -> snowflake.connector.SnowflakeConnection:
    """Key-pair connection. `schema` is the bare layer (BRONZE, SILVER, GOLD); the prefix is added here."""
    return snowflake.connector.connect(
        account=settings.account,
        user=settings.user,
        private_key=load_private_key_der(settings.private_key_path, settings.private_key_passphrase),
        role=settings.role,
        warehouse=settings.warehouse,
        database=settings.database,
        schema=f"{settings.schema_prefix}{schema}",
        session_parameters={"QUERY_TAG": query_tag},
        # Server-side binding: executemany sends a batch as one staged file instead of inlined values.
        paramstyle="qmark",
    )
