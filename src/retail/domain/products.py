"""Catalog changes and the product timeline (SCD2) they build."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import fields as dataclass_fields
from datetime import datetime

from retail.domain import parsing
from retail.domain.models import ProductAttrs, ProductChange, ProductVersion, Rejection, RejectReason

_OPS = ("I", "U", "D")


def parse_catalog_change(raw: bytes | str) -> ProductChange | Rejection:
    try:
        return _parse(raw)
    except parsing.Rejected as rejected:
        return rejected.rejection


def _parse(raw: bytes | str) -> ProductChange:
    message = parsing.load_json(raw)
    if not isinstance(message, dict):
        raise parsing.Rejected(RejectReason.INVALID_VALUE, "not a JSON object")
    op = parsing.text(message, "op")
    if op not in _OPS:
        raise parsing.Rejected(RejectReason.INVALID_VALUE, f"op {op!r}")
    return ProductChange(
        seq=parsing.integer(message, "seq"),
        op=op,
        changed_at=parsing.instant(message, "changed_at"),
        sku=parsing.text(message, "sku"),
        after=None if op == "D" else _attrs(message.get("after")),
    )


def _attrs(after: object) -> ProductAttrs:
    if after is None:
        raise parsing.Rejected(RejectReason.MISSING_FIELD, "after")
    if not isinstance(after, dict):
        raise parsing.Rejected(RejectReason.INVALID_VALUE, "after is not an object")
    names = [f.name for f in dataclass_fields(ProductAttrs) if f.name != "list_price_eur"]
    texts = {name: parsing.text(after, name) for name in names}
    return ProductAttrs(**texts, list_price_eur=parsing.decimal(after, "list_price_eur"))


def _order(change: ProductChange) -> tuple[datetime, int]:
    # seq is not monotonic with changed_at in the source, so it only breaks ties.
    return (change.changed_at, change.seq)


class ProductTimeline:
    """Product versions per SKU, built one change at a time in any arrival order."""

    def __init__(self) -> None:
        self._changes: dict[str, list[ProductChange]] = {}

    def apply(self, change: ProductChange) -> None:
        history = self._changes.setdefault(change.sku, [])
        position = bisect_left(history, _order(change), key=_order)
        if position < len(history) and _order(history[position]) == _order(change):
            return  # redelivered
        history.insert(position, change)

    def product_at(self, sku: str, instant: datetime) -> ProductVersion | None:
        """The version in force at `instant`, strictly: None before the first insert and after a delete."""
        for version in self._versions(sku):
            if version.valid_from <= instant and (version.valid_to is None or instant < version.valid_to):
                return version
        return None

    def product_for_sale(self, sku: str, instant: datetime) -> ProductVersion | None:
        """The product attributes for a sale at `instant`. The sale is never lost to a late or deleted
        catalog entry: before the first version it gets the first one, after a delete the last known one."""
        versions = self._versions(sku)
        started = [v for v in versions if v.valid_from <= instant]
        if started:
            return started[-1]
        return versions[0] if versions else None

    def _versions(self, sku: str) -> list[ProductVersion]:
        history = self._changes.get(sku, [])
        # A delete has no attributes: it only closes the version before it.
        return [
            ProductVersion(
                change.after, change.changed_at, history[i + 1].changed_at if i + 1 < len(history) else None
            )
            for i, change in enumerate(history)
            if change.after is not None
        ]
