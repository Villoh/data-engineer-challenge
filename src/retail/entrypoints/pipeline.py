"""deploy, backfill and run-day commands. Wiring and exit codes only: the rules live in application.ingest."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from dataclasses import dataclass

from retail.application.ingest.pipeline import backfill, deploy, run_day
from retail.config import ConfigError, DbtSettings, KafkaSettings, SnowflakeSettings, SourceSettings
from retail.ports.events import EventStream
from retail.ports.source import SourceClient, SourceError
from retail.ports.warehouse import Transformer, WarehouseWriter

log = logging.getLogger(__name__)

TOPICS = ("pos-a.tickets", "catalog.products")
CONSUMER_GROUP = "ingest"


@dataclass(frozen=True, slots=True)
class Wiring:
    """Factories, so a command only builds (and only needs the settings of) what it uses."""

    source: Callable[[], SourceClient]
    stream: Callable[[], EventStream]
    warehouse: Callable[[], WarehouseWriter]
    transformer: Callable[[], Transformer]
    # deploy always rebuilds from scratch; None means the same transformer as the other commands.
    deploy_transformer: Callable[[], Transformer] | None = None


def run(args: argparse.Namespace, *, wiring: Wiring | None = None) -> int:
    """0 on success, 1 when the source failed the run, 2 for missing configuration.

    Any other error propagates (non-zero exit with its traceback) once the run is recorded as FAILED.
    """
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("retail").setLevel(logging.INFO)  # the Snowflake driver logs every query at INFO
    try:
        _execute(args, wiring or _wiring_from_env())
    except ConfigError as error:
        log.error("configuration error: %s", error)
        return 2
    except SourceError as error:
        log.error("run failed: %s", error)
        return 1
    return 0


def _execute(args: argparse.Namespace, wiring: Wiring) -> None:
    warehouse = wiring.warehouse()
    try:
        if args.command == "deploy":
            deploy(warehouse, (wiring.deploy_transformer or wiring.transformer)())
            return
        common = {"source": wiring.source(), "warehouse": warehouse, "transformer": wiring.transformer()}
        stream = wiring.stream()
        try:
            if args.command == "backfill":
                backfill(**common, stream=stream, from_date=args.from_, to_date=args.to)
            else:
                run_day(**common, stream=stream, day=args.date)
        finally:
            stream.close()
    finally:
        warehouse.close()


def _wiring_from_env() -> Wiring:
    # The adapters are imported inside the factories: a command loads only the drivers it uses.
    def source() -> SourceClient:
        from retail.infrastructure.source_http.client import HttpSourceClient

        return HttpSourceClient(SourceSettings.from_env())

    def stream() -> EventStream:
        from retail.infrastructure.kafka import kafka_stream

        return kafka_stream(KafkaSettings.from_env(), TOPICS, CONSUMER_GROUP)

    def warehouse() -> WarehouseWriter:
        from retail.infrastructure.snowflake.warehouse_writer import snowflake_warehouse

        return snowflake_warehouse(SnowflakeSettings.from_env())

    def transformer() -> Transformer:
        from retail.infrastructure.dbt import DbtTransformer

        settings = DbtSettings.from_env()
        return DbtTransformer(
            full_refresh=settings.rebuild_everything, lookback_hours=settings.lookback_hours
        )

    def deploy_transformer() -> Transformer:
        from retail.infrastructure.dbt import DbtTransformer

        return DbtTransformer(full_refresh=True, lookback_hours=DbtSettings.from_env().lookback_hours)

    return Wiring(source, stream, warehouse, transformer, deploy_transformer)
