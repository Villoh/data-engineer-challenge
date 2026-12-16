"""The key and value of a sales.rejected message (tests/contract/sales-rejected.schema.json)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from retail.domain.models import Rejection
from retail.domain.pii import redact_pii
from retail.ports.events import Message

# redact_pii covers e-mails in broken JSON; a cut inside a loyalty id would still leak its prefix.
_LOYALTY_VALUE = re.compile(r'("\w*loyalty\w*"\s*:\s*")[^"]*"?')


def encode_rejected(rejection: Rejection, source: Message, rejected_at: datetime) -> tuple[str, bytes]:
    """Key = position of the source message, so publishing the same rejection again is idempotent."""
    document = {
        "reason": rejection.reason.value,
        "detail": rejection.detail,
        "source_topic": source.topic,
        "partition": source.partition,
        "offset": source.offset,
        "source_key": source.key.decode(errors="replace") if source.key is not None else None,
        "rejected_at": rejected_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        # Same redaction as bronze: the customer object goes, and e-mail values of broken JSON too.
        "payload": _LOYALTY_VALUE.sub(
            r'\1[redacted]"', redact_pii((source.value or b"").decode(errors="replace"))
        ),
    }
    return f"{source.topic}/{source.partition}/{source.offset}", json.dumps(document).encode()
