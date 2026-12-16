import json
import re

import pytest

from retail.domain.pii import redact_pii
from tests.unit.fixtures import ticket_cases, ticket_message, ticket_messages

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def without_customer(raw: str) -> dict:
    ticket = json.loads(raw)
    ticket.pop("customer", None)
    return ticket


# --- valid JSON: the customer object is dropped, nothing else changes ---


@pytest.mark.parametrize("case", ["sale_with_customer", "sale_online", "return_of_known"])
def test_the_customer_is_dropped_from_a_valid_ticket(case):
    raw = ticket_message(case)
    assert "@" in raw
    redacted = redact_pii(raw)
    assert json.loads(redacted) == without_customer(raw)
    assert not EMAIL.search(redacted)


def test_a_ticket_without_customer_keeps_all_its_data():
    raw = ticket_message("sale_float")
    assert json.loads(redact_pii(raw)) == without_customer(raw)


def test_amounts_keep_their_json_type_and_text():
    raw = (
        '{"customer":{"email":"a@b.es"},"lines":[{"net_amount":62.73,"gross_amount":"75.90","discount":0.0}]}'
    )
    redacted = redact_pii(raw)
    assert '"net_amount":62.73' in redacted.replace(" ", "")
    assert '"gross_amount":"75.90"' in redacted.replace(" ", "")
    assert '"discount":0.0' in redacted.replace(" ", "")


def test_valid_json_that_is_not_an_object_is_returned_with_its_content():
    assert json.loads(redact_pii("[1, 2]")) == [1, 2]
    assert json.loads(redact_pii(ticket_message("heartbeat"))) == json.loads(ticket_message("heartbeat"))


# --- not valid JSON: the e-mail value is redacted in the text ---


def test_a_truncated_message_keeps_its_text_but_not_the_email():
    raw = '{"ticket_id":"T-1","customer":{"loyalty_id":"L1","email":"cliente.62@example.com"},"lines":[{"li'
    redacted = redact_pii(raw)
    assert not EMAIL.search(redacted)
    assert "cliente.62" not in redacted
    assert '"ticket_id":"T-1"' in redacted


@pytest.mark.parametrize("spacing", ['"email":"{}"', '"email": "{}"', '"email" :  "{}"'])
def test_the_email_is_redacted_whatever_the_spacing(spacing):
    raw = '{"customer":{' + spacing.format("a.b@example.com") + ',"x'
    assert "a.b@example.com" not in redact_pii(raw)


def test_every_email_of_a_broken_message_is_redacted():
    raw = '{"customer":{"email":"a@example.com"},"other":{"email":"b@example.com"},"lines":[{"li'
    assert not EMAIL.search(redact_pii(raw))


def test_the_fixture_with_truncated_json_has_no_email_after_redaction():
    raw = ticket_message("malformed_json")
    with pytest.raises(json.JSONDecodeError):
        json.loads(raw)
    assert "ticket_id" in redact_pii(raw)
    assert not EMAIL.search(redact_pii(raw))


def test_no_prefix_of_a_ticket_with_a_customer_leaks_the_email():
    raw = ticket_message("sale_with_customer")
    start = EMAIL.search(raw).group().split(".")[0]  # "cliente": a cut inside the address must not leak it
    assert raw.count(start) == 1
    for cut in range(len(raw)):
        redacted = redact_pii(raw[:cut])
        assert "@" not in redacted, raw[:cut]
        assert start not in redacted, raw[:cut]


def test_no_prefix_of_a_ticket_with_a_customer_leaks_the_loyalty_id():
    raw = ticket_message("sale_with_customer")
    loyalty = re.search(r'"loyalty_id":"(L\d+)"', raw).group(1)  # a cut inside the id must not leave a prefix
    for cut in range(len(raw)):
        redacted = redact_pii(raw[:cut])
        assert loyalty[:3] not in redacted, raw[:cut]
        assert not re.search(r'"loyalty_id"\s*:\s*"[^\[]', redacted), raw[:cut]


# --- the whole fixture set ---


def test_no_fixture_message_keeps_an_email_after_redaction():
    for case in ticket_cases():
        for raw in ticket_messages(case):
            assert not EMAIL.search(redact_pii(raw)), case
