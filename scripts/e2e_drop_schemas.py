"""Drop the schemas an e2e run created, and only those: `python scripts/e2e_drop_schemas.py --prefix ci123_`.

The prefix must look like a CI one, so this can never touch BRONZE, SILVER or GOLD (nor a developer's prefix).
Settings come from the environment through retail.config, like everything else.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e2e_lib import check_prefix  # noqa: E402

LAYERS = ("BRONZE", "SILVER", "GOLD")
log = logging.getLogger("e2e_drop_schemas")


def schemas_to_drop(prefix: str) -> list[str]:
    check_prefix(prefix)
    return [f"{prefix}{layer}".upper() for layer in LAYERS]


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--prefix", required=True)
    args = parser.parse_args(argv)
    try:
        names = schemas_to_drop(args.prefix)
    except ValueError as error:
        log.error("refused: %s", error)
        return 2

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from retail.config import SnowflakeSettings
    from retail.infrastructure.snowflake.connection import connect

    # Connect without any prefix to PUBLIC: the CI schemas may never have been created.
    settings = dataclasses.replace(SnowflakeSettings.from_env(), schema_prefix="")
    connection = connect(settings, schema="PUBLIC", query_tag="e2e-cleanup")
    try:
        with connection.cursor() as cursor:
            for name in names:  # validated above: letters, digits and underscores only
                cursor.execute(f"DROP SCHEMA IF EXISTS {name} CASCADE")
                log.info("dropped schema %s", name)
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
