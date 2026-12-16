"""The reconcile command: read-only comparison of the gold view, sales.enriched and the source totals.

Wiring and exit codes only: 0 when nothing but settling days differs, 1 when something else does or the
source is unavailable, 2 for missing configuration.
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from retail.application.ingest.reconcile import format_report, reconcile
from retail.config import ConfigError, KafkaSettings, SnowflakeSettings, SourceSettings
from retail.ports.events import EventStream
from retail.ports.source import SourceClient, SourceError
from retail.ports.warehouse import SalesLineReader

log = logging.getLogger(__name__)

TOPIC = "sales.enriched"


@dataclass(frozen=True, slots=True)
class Wiring:
    sales_lines: Callable[[], SalesLineReader]
    topic: Callable[[], EventStream]
    source: Callable[[], SourceClient]


def run(args: argparse.Namespace, *, wiring: Wiring | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("retail").setLevel(logging.INFO)
    try:
        return _reconcile(args, wiring or _wiring_from_env())
    except ConfigError as error:
        log.error("configuration error: %s", error)
        return 2
    except SourceError as error:
        log.error("reconciliation failed: %s", error)
        return 1


def _reconcile(args: argparse.Namespace, wiring: Wiring) -> int:
    sales_lines = wiring.sales_lines()
    try:
        topic = wiring.topic()
        try:
            report = reconcile(
                sales_lines=sales_lines, topic=topic, source=wiring.source(), settle_days=args.settle_days
            )
        finally:
            topic.close()
    finally:
        sales_lines.close()
    sys.stdout.write(format_report(report))
    return 0 if report.ok else 1


def _wiring_from_env() -> Wiring:
    def sales_lines() -> SalesLineReader:
        from retail.infrastructure.snowflake.sales_line_reader import snowflake_sales_lines

        return snowflake_sales_lines(SnowflakeSettings.from_env())

    def topic() -> EventStream:
        from retail.infrastructure.kafka import kafka_stream

        # A group of its own and nothing is ever committed: reading must not disturb anybody.
        return kafka_stream(KafkaSettings.from_env(), [TOPIC], f"reconcile-{uuid.uuid4().hex[:8]}")

    def source() -> SourceClient:
        from retail.infrastructure.source_http.client import HttpSourceClient

        return HttpSourceClient(SourceSettings.from_env())

    return Wiring(sales_lines, topic, source)
