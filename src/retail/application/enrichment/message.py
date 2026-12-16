"""The value of a sales.enriched message (contracts/sales-enriched.schema.json)."""

from __future__ import annotations

import json
from datetime import UTC

from retail.domain.models import EnrichedLine


def encode_enriched(line: EnrichedLine) -> bytes:
    # json.dumps cannot write a Decimal as a number, and going through float would corrupt the amounts,
    # so numbers are written as the decimal's own text.
    fields = {
        "ticket_id": json.dumps(line.ticket_id),
        "line_no": str(line.line_no),
        "line_type": json.dumps(line.line_type.value),
        "business_date": json.dumps(line.business_date.isoformat()),
        "store_code": json.dumps(line.store_code),
        "region": json.dumps(line.region),
        "sku": json.dumps(line.sku),
        "family": json.dumps(line.family),
        "list_price_eur": format(line.list_price_eur, "f"),
        "channel": json.dumps(line.channel.value),
        "quantity": str(line.quantity),
        "net_amount_local": format(line.net_amount_local, "f"),
        "currency": json.dumps(line.currency),
        "net_amount_eur": format(line.net_amount_eur, "f"),
        "event_ts": json.dumps(line.event_ts.astimezone(UTC).isoformat().replace("+00:00", "Z")),
    }
    return ("{" + ",".join(f'"{name}":{value}' for name, value in fields.items()) + "}").encode()
