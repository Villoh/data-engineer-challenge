"""Remove personal data from a raw message before it is stored."""

from __future__ import annotations

import json
import re

# The closing quote is optional: a truncated message can end inside the address.
_EMAIL_VALUE = re.compile(r'("\w*email"\s*:\s*")[^"]*"?')


def redact_pii(raw: str) -> str:
    """Valid JSON loses its customer object. Anything else is kept as text with e-mail values replaced."""
    try:
        message = json.loads(raw)
    except ValueError:
        return _EMAIL_VALUE.sub(r'\1[redacted]"', raw)
    if isinstance(message, dict):
        message.pop("customer", None)
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False)
