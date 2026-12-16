"""The value and key of a sales.rejected message: its JSON Schema, and what the encoder writes."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import jsonschema
import pytest

from retail.application.enrichment.rejected import encode_rejected
from retail.domain.models import Rejection, RejectReason
from retail.ports.events import Message
from tests.unit.fixtures import ticket_message

SCHEMA = json.loads((Path(__file__).parent / "sales-rejected.schema.json").read_text())
NOW = datetime(2026, 11, 12, 9, 30, 15, tzinfo=UTC)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
FINAL_REASONS = [reason for reason in RejectReason if reason is not RejectReason.UNKNOWN_PRODUCT]


def message(value: bytes | None = b"{}", key: bytes | None = b"ES-VGO-001") -> Message:
    return Message("pos-a.tickets", 2, 41, key, value, {}, 1_700_000_000_000)


def encoded(rejection: Rejection, source: Message) -> tuple[str, dict]:
    key, value = encode_rejected(rejection, source, NOW)
    document = json.loads(value)
    jsonschema.validate(document, SCHEMA)
    return key, document


def test_the_schema_is_a_valid_json_schema():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_the_schema_lists_every_final_reason_and_never_an_unknown_product():
    # A line without a product waits for its catalog row: it is pending, not rejected.
    assert set(SCHEMA["properties"]["reason"]["enum"]) == {r.value for r in FINAL_REASONS}


@pytest.mark.parametrize("reason", FINAL_REASONS)
def test_every_final_reason_encodes_to_a_valid_message(reason):
    encoded(Rejection(reason, "some detail"), message())


def test_the_key_is_the_position_of_the_source_message_so_a_republish_is_idempotent():
    first, _ = encode_rejected(Rejection(RejectReason.NOT_A_TICKET, "x"), message(), NOW)
    again, _ = encode_rejected(Rejection(RejectReason.NOT_A_TICKET, "x"), message(), NOW + timedelta(hours=1))
    assert first == again == "pos-a.tickets/2/41"


def test_the_fields_describe_the_rejection_and_where_the_message_came_from():
    _, document = encoded(Rejection(RejectReason.MISSING_FIELD, "qty"), message(b'{"ticket_id":"T-1"}'))
    assert document == {
        "reason": "MISSING_FIELD",
        "detail": "qty",
        "source_topic": "pos-a.tickets",
        "partition": 2,
        "offset": 41,
        "source_key": "ES-VGO-001",
        "rejected_at": "2026-11-12T09:30:15Z",
        "payload": '{"ticket_id":"T-1"}',
    }


def test_rejected_at_is_written_in_utc_whatever_the_zone_of_the_clock():
    madrid = datetime(2026, 11, 12, 10, 30, 15, tzinfo=timezone(timedelta(hours=1)))
    _, value = encode_rejected(Rejection(RejectReason.NOT_A_TICKET, "x"), message(), madrid)
    assert json.loads(value)["rejected_at"] == "2026-11-12T09:30:15Z"


def test_a_message_without_key_or_value_is_still_a_valid_rejection():
    _, document = encoded(Rejection(RejectReason.MALFORMED_JSON, "empty"), message(value=None, key=None))
    assert document["source_key"] is None
    assert document["payload"] == ""


def test_bytes_that_are_not_utf8_do_not_break_the_encoder():
    _, document = encoded(Rejection(RejectReason.MALFORMED_JSON, "binary"), message(b"\xff\xfe{"))
    assert isinstance(document["payload"], str)


def test_a_valid_ticket_loses_its_customer_and_keeps_the_rest():
    raw = ticket_message("sale_with_customer")
    customer = json.loads(raw)["customer"]
    _, document = encoded(Rejection(RejectReason.UNKNOWN_STORE, "XX"), message(raw.encode()))

    kept = json.loads(document["payload"])
    assert "customer" not in kept
    assert kept["ticket_id"] == json.loads(raw)["ticket_id"]
    assert customer["email"] not in document["payload"]
    assert customer["loyalty_id"] not in document["payload"]


def test_no_prefix_of_a_truncated_ticket_leaks_the_email_or_the_loyalty_id():
    raw = ticket_message("sale_online")
    customer = json.loads(raw)["customer"]
    email_start, loyalty_start = customer["email"].split(".")[0], customer["loyalty_id"][:4]
    assert raw.count(email_start) == 1 and raw.count(loyalty_start) == 1
    for cut in range(len(raw)):
        _, document = encoded(Rejection(RejectReason.MALFORMED_JSON, "cut"), message(raw[:cut].encode()))
        payload = document["payload"]
        assert not EMAIL.search(payload), raw[:cut]
        assert email_start not in payload, raw[:cut]
        assert loyalty_start not in payload, raw[:cut]


@pytest.mark.parametrize(
    "broken",
    [
        {},
        {"reason": "SOMETHING_ELSE"},
        {"reason": "UNKNOWN_PRODUCT"},
        {"offset": -1},
        {"rejected_at": "2026-11-12T09:30:15+01:00"},
        {"extra": "field"},
    ],
)
def test_the_schema_rejects_documents_that_break_the_contract(broken):
    _, valid = encoded(Rejection(RejectReason.NOT_A_TICKET, "x"), message())
    document = {**valid, **broken} if broken else {k: v for k, v in valid.items() if k != "payload"}
    assert not jsonschema.Draft202012Validator(SCHEMA).is_valid(document)
