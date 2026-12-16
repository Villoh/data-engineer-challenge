import pytest

from retail.config import KafkaSettings
from retail.infrastructure.kafka import BrokerUnavailableError, check_broker


def test_an_unreachable_broker_fails_fast_with_its_address_in_the_message():
    settings = KafkaSettings(bootstrap_servers="127.0.0.1:1", group_prefix="")
    with pytest.raises(BrokerUnavailableError, match="127.0.0.1:1"):
        check_broker(settings, timeout_s=1.0)
