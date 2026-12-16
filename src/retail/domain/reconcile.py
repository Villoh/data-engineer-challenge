"""Pure core of the final verification: view against topic, and gold totals against the source totals."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from retail.domain.models import ControlTotal, EnrichedLine, LineType

_CENT = Decimal("0.01")
# event_ts is not a column of the view, so it cannot be compared.
_LINE_FIELDS = [f.name for f in fields(EnrichedLine) if f.name != "event_ts"]

type StoreDay = tuple[str, date]


@dataclass(frozen=True, slots=True)
class FieldMismatch:
    key: str
    field: str
    view: object
    topic: object


@dataclass(frozen=True, slots=True)
class LineDiff:
    only_in_view: tuple[str, ...]
    only_in_topic: tuple[str, ...]
    mismatches: tuple[FieldMismatch, ...]

    @property
    def is_empty(self) -> bool:
        return not (self.only_in_view or self.only_in_topic or self.mismatches)


@dataclass(frozen=True, slots=True)
class Totals:
    """Totals of one store and business date, in local currency, as the control totals define them."""

    tickets: int  # distinct tickets with at least one SALE line
    sales_units: int
    sales_net_local: Decimal
    returns_units: int
    returns_net_local: Decimal


@dataclass(frozen=True, slots=True)
class Discrepancy:
    """One total that differs. For a row present on one side only, field says which side lacks it."""

    store_code: str
    business_date: date
    field: str
    expected: int | Decimal | None
    actual: int | Decimal | None
    difference: int | Decimal | None  # actual - expected


_IDLE = Totals(0, 0, Decimal(0), 0, Decimal(0))


def _comparable(value: object) -> object:
    return value.quantize(_CENT, ROUND_HALF_UP) if isinstance(value, Decimal) else value


def diff_lines(view: Mapping[str, EnrichedLine], topic: Mapping[str, EnrichedLine]) -> LineDiff:
    """Amounts are compared exactly after rounding to cents."""
    mismatches = tuple(
        FieldMismatch(key, name, getattr(view[key], name), getattr(topic[key], name))
        for key in sorted(view.keys() & topic.keys())
        for name in _LINE_FIELDS
        if _comparable(getattr(view[key], name)) != _comparable(getattr(topic[key], name))
    )
    return LineDiff(
        only_in_view=tuple(sorted(view.keys() - topic.keys())),
        only_in_topic=tuple(sorted(topic.keys() - view.keys())),
        mismatches=mismatches,
    )


def control_totals_from_lines(lines: Iterable[EnrichedLine]) -> dict[StoreDay, Totals]:
    totals: dict[StoreDay, Totals] = {}
    sale_tickets: defaultdict[StoreDay, set[str]] = defaultdict(set)
    for line in lines:
        key = (line.store_code, line.business_date)
        current = totals.get(key, _IDLE)
        if line.line_type is LineType.SALE:
            sale_tickets[key].add(line.ticket_id)
            current = replace(
                current,
                sales_units=current.sales_units + line.quantity,
                sales_net_local=current.sales_net_local + line.net_amount_local,
            )
        else:
            current = replace(
                current,
                returns_units=current.returns_units + line.quantity,
                returns_net_local=current.returns_net_local + line.net_amount_local,
            )
        totals[key] = current
    return {key: replace(total, tickets=len(sale_tickets[key])) for key, total in totals.items()}


def _totals_of(expected: ControlTotal) -> Totals:
    return Totals(
        expected.tickets,
        expected.sales_units,
        expected.sales_net,
        expected.returns_units,
        expected.returns_net,
    )


def diff_control_totals(
    expected: Iterable[ControlTotal], actual: Mapping[StoreDay, Totals]
) -> list[Discrepancy]:
    """Amounts may differ by up to a cent. A row listed by one side only is a discrepancy unless idle:
    the source may or may not list days without activity."""
    expected_by_key = {(t.store_code, t.business_date): _totals_of(t) for t in expected}
    found: list[Discrepancy] = []
    for key in sorted(expected_by_key.keys() | actual.keys()):
        store_code, day = key
        want, got = expected_by_key.get(key), actual.get(key)
        if want is None or got is None:
            listed = got if want is None else want
            if listed != _IDLE:
                side = "missing_in_expected" if want is None else "missing_in_actual"
                found.append(Discrepancy(store_code, day, side, None, None, None))
            continue
        for f in fields(Totals):
            e, a = getattr(want, f.name), getattr(got, f.name)
            difference = a - e
            tolerance = _CENT if isinstance(e, Decimal) else 0
            if abs(difference) > tolerance:
                found.append(Discrepancy(store_code, day, f.name, e, a, difference))
    return found


def _examples[T](items: Sequence[T], limit: int, render: Callable[[T], str]) -> list[str]:
    shown = [f"  {render(item)}" for item in items[:limit]]
    if len(items) > limit:
        shown.append(f"  ... and {len(items) - limit} more")
    return shown


def format_line_diff(diff: LineDiff, limit: int = 5) -> str:
    if diff.is_empty:
        return "no differences between the view and the topic"
    per_field = ", ".join(f"{name}: {n}" for name, n in Counter(m.field for m in diff.mismatches).items())
    return "\n".join(
        [
            f"lines only in view: {len(diff.only_in_view)}",
            *_examples(diff.only_in_view, limit, str),
            f"lines only in topic: {len(diff.only_in_topic)}",
            *_examples(diff.only_in_topic, limit, str),
            f"field mismatches: {len(diff.mismatches)}" + (f" ({per_field})" if per_field else ""),
            *_examples(diff.mismatches, limit, lambda m: f"{m.key} {m.field}: view={m.view} topic={m.topic}"),
        ]
    )


def _describe(d: Discrepancy) -> str:
    where = f"{d.store_code} {d.business_date.isoformat()} {d.field}"
    if d.difference is None:
        return where
    return f"{where}: expected {d.expected} actual {d.actual} (difference {d.difference})"


def format_discrepancies(found: Sequence[Discrepancy], limit: int = 5) -> str:
    if not found:
        return "no discrepancies between the totals"
    per_field = ", ".join(f"{name}: {n}" for name, n in Counter(d.field for d in found).items())
    return "\n".join([f"{len(found)} discrepancies ({per_field})", *_examples(found, limit, _describe)])
