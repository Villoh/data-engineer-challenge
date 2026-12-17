from __future__ import annotations

import snowflake.connector

from retail.config import SnowflakeSettings


def connect(
    settings: SnowflakeSettings, *, schema: str, query_tag: str
) -> snowflake.connector.SnowflakeConnection:
    """Key-pair connection. `schema` is the bare layer (BRONZE, SILVER, GOLD); the prefix is added here."""
    return snowflake.connector.connect(
        account=settings.account,
        user=settings.user,
        private_key_file=settings.private_key_path,
        private_key_password=settings.private_key_passphrase,
        role=settings.role,
        warehouse=settings.warehouse,
        database=settings.database,
        schema=f"{settings.schema_prefix}{schema}",
        session_parameters={"QUERY_TAG": query_tag},
        # Server-side binding: executemany sends a batch as one staged file instead of inlined values.
        paramstyle="qmark",
    )
