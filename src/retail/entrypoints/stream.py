"""`python -m retail stream`: wiring, shutdown and the loop. The rules live in application/enrichment."""

from __future__ import annotations

import argparse
import logging
import signal
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from retail.application.enrichment.reference import ReferenceFeed
from retail.application.enrichment.service import EnrichmentService
from retail.config import ConfigError, KafkaSettings, SourceSettings
from retail.infrastructure.kafka import (
    BrokerUnavailableError,
    TopicError,
    check_broker,
    ensure_topic,
    kafka_publisher,
    kafka_rejection_sink,
    kafka_stream,
)
from retail.infrastructure.source_http.client import HttpSourceClient
from retail.ports.source import SourceError

logger = logging.getLogger(__name__)

TICKETS_TOPIC = "pos-a.tickets"
CATALOG_TOPIC = "catalog.products"
TICKETS_GROUP = "enrichment"
CATALOG_GROUP = "enrichment-catalog"  # never commits: the catalog is replayed on every start


@contextmanager
def terminate_on_sigterm(stop: threading.Event) -> Iterator[None]:
    previous = signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def serve(service: EnrichmentService, stop: threading.Event) -> int:
    """Run cycles until `stop` is set. A cycle in progress always completes (publish, flush, commit)."""
    try:
        service.start()
        while not stop.is_set():
            service.step()
    finally:
        service.close()
    return 0


def run(_: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        kafka = KafkaSettings.from_env()
        source = HttpSourceClient(SourceSettings.from_env())
        check_broker(kafka)
        try:
            ensure_topic(kafka, kafka.rejected_topic)
        except TopicError as error:
            # The enriched flow does not depend on it: rejects will be counted as not delivered.
            logger.warning("rejected topic %s is not available: %s", kafka.rejected_topic, error)
        service = EnrichmentService(
            tickets=kafka_stream(kafka, [TICKETS_TOPIC], TICKETS_GROUP),
            catalog=kafka_stream(kafka, [CATALOG_TOPIC], CATALOG_GROUP),
            publisher=kafka_publisher(kafka),
            reference=ReferenceFeed(source),
            rejections=kafka_rejection_sink(kafka),
        )
        stop = threading.Event()
        with terminate_on_sigterm(stop):
            return serve(service, stop)
    except (ConfigError, BrokerUnavailableError, SourceError) as error:
        logger.error("stream failed: %s", error)
        return 1
