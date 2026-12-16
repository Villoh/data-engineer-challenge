"""Enrich a ticket line with the store, product and FX reference data in force at the time of the sale."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from retail.domain.calendar import business_date
from retail.domain.fx import rate_as_of
from retail.domain.models import EnrichedLine, FxRate, Rejection, RejectReason, TicketLine
from retail.domain.products import ProductTimeline
from retail.domain.stores import StoreTimeline, store_for_sale

_CENT = Decimal("0.01")


@dataclass
class ReferenceData:
    """What enrich_line needs to know. Built once and reused for every line.

    Stores and FX are immutable here: when they change, build a new ReferenceData. The product timeline
    is the exception: it is updated in place with `products.apply(change)` as the catalog advances.
    """

    stores: StoreTimeline
    products: ProductTimeline
    fx_rates: Sequence[FxRate]
    _rates_by_currency: dict[str, list[FxRate]] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._rates_by_currency = defaultdict(list)
        for rate in self.fx_rates:
            self._rates_by_currency[rate.currency].append(rate)

    def rate_as_of(self, currency: str, day: date) -> Decimal | None:
        # shortcut: linear scan of one currency's rates, switch to bisect if the history grows to years.
        return rate_as_of(currency, day, self._rates_by_currency.get(currency, ()))


def enrich_line(line: TicketLine, ref: ReferenceData) -> EnrichedLine | Rejection:
    """Region at the business date, family and list price at the event instant, FX as of the business date.

    Late or missing snapshots and catalog entries never drop a sale (see the *_for_sale lookups):
    only an entity without any history, or a currency without a rate, is rejected.
    """
    # The timezone never changes, so any version of the store gives the right one.
    any_version = store_for_sale(ref.stores, line.store_code, line.event_ts.date())
    if any_version is None:
        return Rejection(RejectReason.UNKNOWN_STORE, line.store_code)
    day = business_date(line.event_ts, any_version.record.timezone)
    store = store_for_sale(ref.stores, line.store_code, day)
    assert store is not None  # the store has history: checked above

    product = ref.products.product_for_sale(line.sku, line.event_ts)
    if product is None:
        return Rejection(RejectReason.UNKNOWN_PRODUCT, line.sku)

    rate = ref.rate_as_of(line.currency, day)
    if rate is None:
        return Rejection(RejectReason.NO_FX_RATE, f"{line.currency} on or before {day}")

    return EnrichedLine(
        ticket_id=line.ticket_id,
        line_no=line.line_no,
        line_type=line.line_type,
        business_date=day,
        store_code=line.store_code,
        region=store.record.region,
        sku=line.sku,
        family=product.attrs.family,
        list_price_eur=product.attrs.list_price_eur,
        channel=line.channel,
        quantity=line.quantity,
        net_amount_local=line.net_amount_local,
        currency=line.currency,
        net_amount_eur=(line.net_amount_local / rate).quantize(_CENT, ROUND_HALF_UP),
        event_ts=line.event_ts,
    )
