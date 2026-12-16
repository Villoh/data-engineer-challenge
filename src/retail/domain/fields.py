"""Typed readers for the fields of a decoded JSON message. They raise Rejected with the reason to report."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from retail.domain.models import Rejection, RejectReason


class Rejected(Exception):
    def __init__(self, reason: RejectReason, detail: str) -> None:
        super().__init__(detail)
        self.rejection = Rejection(reason, detail)


def load_json(raw: bytes | str) -> object:
    try:
        return json.loads(raw)
    except ValueError as e:  # JSONDecodeError and UnicodeDecodeError
        raise Rejected(RejectReason.MALFORMED_JSON, str(e)) from e


def enum_of[E: StrEnum](kind: type[E], value: object, name: str) -> E:
    try:
        return kind(value)
    except ValueError as e:
        raise Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}") from e


def field(obj: dict, name: str) -> object:
    if name not in obj:
        raise Rejected(RejectReason.MISSING_FIELD, name)
    return obj[name]


def text(obj: dict, name: str) -> str:
    value = field(obj, name)
    if not isinstance(value, str):
        raise Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}")
    return value


def integer(obj: dict, name: str) -> int:
    number = decimal(obj, name)
    if number != number.to_integral_value():
        raise Rejected(RejectReason.INVALID_VALUE, f"{name} {number} is not an integer")
    return int(number)


def decimal(obj: dict, name: str) -> Decimal:
    value = field(obj, name)
    try:
        # str() because Decimal(float) would keep the binary error. The comma is a decimal separator.
        number = Decimal(str(value).replace(",", "."))
    except InvalidOperation as e:
        raise Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}") from e
    if not number.is_finite():
        raise Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}")
    return number


def instant(obj: dict, name: str) -> datetime:
    value = text(obj, name)
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as e:
        raise Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r}") from e
    if moment.tzinfo is None:
        raise Rejected(RejectReason.INVALID_VALUE, f"{name} {value!r} has no offset")
    return moment.astimezone(UTC)
