"""Remove personal data from a raw message before it is stored."""

from __future__ import annotations

import json
import re

# The closing quote is optional: a truncated message can end inside the value.
_PERSONAL_VALUE = re.compile(r'("\w*(?:email|loyalty)\w*"\s*:\s*")[^"]*"?')


def redact_pii(raw: str) -> str:
    """Valid JSON loses its customer object. Anything else is kept as text with e-mail and loyalty id values replaced."""
    try:
        message = json.loads(raw)
    except ValueError:
        return _PERSONAL_VALUE.sub(r'\1[redacted]"', raw)
    if isinstance(message, dict):
        message.pop("customer", None)
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False)
