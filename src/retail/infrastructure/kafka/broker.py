"""Startup check: a consumer or producer never fails when the broker is down, it retries silently."""

from __future__ import annotations

from confluent_kafka import KafkaException
from confluent_kafka.admin import AdminClient

from retail.config import KafkaSettings


class BrokerUnavailableError(Exception):
    pass


def check_broker(settings: KafkaSettings, timeout_s: float = 10.0) -> None:
    try:
        AdminClient({"bootstrap.servers": settings.bootstrap_servers}).list_topics(timeout=timeout_s)
    except KafkaException as error:
        raise BrokerUnavailableError(
            f"Kafka at {settings.bootstrap_servers} did not answer within {timeout_s:g}s: {error}"
        ) from error
