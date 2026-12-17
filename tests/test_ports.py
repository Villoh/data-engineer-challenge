"""Every adapter declares the port it implements and leaves no abstract method behind."""

import inspect

import pytest

from retail.infrastructure.dbt import DbtTransformer
from retail.infrastructure.kafka import (
    KafkaEventPublisher,
    KafkaEventStream,
    KafkaRejectionSink,
    KafkaTopicReader,
)
from retail.infrastructure.metrics import PrometheusMetrics
from retail.infrastructure.snowflake.kpi_reader import SnowflakeKpiReadModel
from retail.infrastructure.snowflake.sales_line_reader import SnowflakeSalesLines
from retail.infrastructure.snowflake.warehouse_writer import SnowflakeWarehouse
from retail.infrastructure.source_http.client import HttpSourceClient
from retail.ports.events import EventPublisher, EventStream, TopicReader
from retail.ports.metrics import Metrics, NoOpMetrics
from retail.ports.reading import KpiReadModel, SalesLineReader
from retail.ports.rejections import RejectionSink
from retail.ports.source import SourceClient
from retail.ports.warehouse import Transformer, WarehouseWriter

IMPLEMENTATIONS = [
    (KafkaEventStream, EventStream),
    (KafkaEventPublisher, EventPublisher),
    (KafkaRejectionSink, RejectionSink),
    (KafkaTopicReader, TopicReader),
    (PrometheusMetrics, Metrics),
    (NoOpMetrics, Metrics),
    (HttpSourceClient, SourceClient),
    (SnowflakeWarehouse, WarehouseWriter),
    (SnowflakeSalesLines, SalesLineReader),
    (SnowflakeKpiReadModel, KpiReadModel),
    (DbtTransformer, Transformer),
]


@pytest.mark.parametrize(("adapter", "port"), IMPLEMENTATIONS, ids=lambda c: c.__name__)
def test_the_adapter_inherits_its_port_and_implements_all_of_it(adapter, port):
    assert issubclass(adapter, port)
    assert not inspect.isabstract(adapter), sorted(adapter.__abstractmethods__)
