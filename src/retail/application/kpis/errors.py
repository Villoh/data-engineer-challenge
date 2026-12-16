from __future__ import annotations

from collections.abc import Iterable, Mapping
from http import HTTPStatus
from typing import Any


class InvalidParams(ValueError):
    """The request is well formed but breaks a business rule (period order, maximum range)."""


class StoreNotFound(LookupError):
    pass


class ReadModelUnavailable(RuntimeError):
    """Nothing was ever loaded: the warehouse is unreachable or not deployed. Not the same as empty."""


_STATUS = {
    InvalidParams: (400, None),
    StoreNotFound: (404, None),
    ReadModelUnavailable: (503, "Read model unavailable"),
}
BUSINESS_ERRORS = tuple(_STATUS)


def problem(status: int, detail: str, title: str | None = None) -> dict[str, Any]:
    """Body of an RFC 9457 problem, the one error shape of the API and of the MCP tools."""
    return {
        "type": "about:blank",
        "title": title or HTTPStatus(status).phrase,
        "status": status,
        "detail": detail,
    }


def business_problem(error: InvalidParams | StoreNotFound | ReadModelUnavailable) -> dict[str, Any]:
    status, title = _STATUS[type(error)]
    return problem(status, str(error), title)


def invalid_request(errors: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """400 for arguments that fail type validation (pydantic error dicts)."""
    return problem(400, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in errors))
