"""Pure helpers of scripts/e2e.sh (stdlib only): which days to run, what a report proved, what a prefix may be.

Called by the shell script as `python3 scripts/e2e_lib.py <command>`; imported as a module by the tests.
"""

from __future__ import annotations

import json
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

# The stream samples its caught-up gauge at most every 5 s; trust a sample only from a cycle that ended later
# than the last clock move plus this margin.
CAUGHT_UP_MARGIN_S = 7
SMOKE_DAYS = 3
_PREFIX = re.compile(r"ci[0-9a-z]+_")
_SETTLED_UP_TO = re.compile(r"^== settled days \(up to (\d{4}-\d{2}-\d{2})\)", re.MULTILINE)
_CHECKED = re.compile(r"^control totals checked for (\d+) days", re.MULTILINE)


def plan(start: date, end: date, days: int) -> list[tuple[date, date]]:
    """(business day, source clock that publishes it) for the first `days` days. Day D is published when the
    clock reaches D + 1. Asking for more than the dataset has gives the whole dataset."""
    if days < 1:
        raise ValueError(f"E2E_DAYS / --days must be at least 1, got {days}")
    span = (end - start).days + 1
    return [(start + timedelta(days=i), start + timedelta(days=i + 1)) for i in range(min(days, span))]


def read_period(manifest: Path) -> tuple[date, date]:
    period = json.loads(Path(manifest).read_text(encoding="utf-8")).get("period")
    if not period or "start" not in period or "end" not in period:
        raise ValueError(f"{manifest} has no period.start / period.end")
    return date.fromisoformat(period["start"]), date.fromisoformat(period["end"])


def metric_value(text: str, name: str, labels: str | None = None) -> float | None:
    """One sample of a Prometheus text exposition, `labels` being the text inside the braces."""
    wanted = f"{name}{{{labels}}}" if labels else name
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        sample, _, value = line.rpartition(" ")
        if sample == wanted:
            return float(value)
    return None


def stream_caught_up(text: str, since: float) -> bool:
    caught_up = metric_value(text, "retail_stream_caught_up")
    last_step = metric_value(text, "retail_stream_last_step_timestamp_seconds")
    if caught_up is None or last_step is None:
        return False
    return caught_up == 1 and last_step >= since + CAUGHT_UP_MARGIN_S


def check_prefix(prefix: str) -> None:
    """The only prefixes the e2e creates, and the only ones it may drop: never BRONZE, SILVER or GOLD."""
    if not _PREFIX.fullmatch(prefix):
        raise ValueError(f"prefix {prefix!r} is not a CI prefix (ci<lowercase letters or digits>_)")


def settle_days() -> int:
    """What `make reconcile` uses, read from its CLI so the number lives in one place."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from retail.entrypoints.cli import build_parser

    return build_parser().parse_args(["reconcile"]).settle_days


def default_days() -> int:
    return settle_days() + 3


def expected_settled(days: int, settle: int) -> int:
    """Settled days at the end of a run: after `days` days the clock stands on the first day plus `days`."""
    return min(days, max(0, days - settle + 1))


def settled_days(report: str, period_start: date) -> int:
    """How many days the reconcile report compared as settled (its totals and its lines)."""
    report = report.replace("\r", "")  # `docker compose run` may allocate a TTY
    up_to, checked = _SETTLED_UP_TO.search(report), _CHECKED.search(report)
    if not up_to or not checked:
        raise ValueError("the reconcile report has no 'settled days' section: format changed?")
    settled = (date.fromisoformat(up_to.group(1)) - period_start).days + 1
    return min(int(checked.group(1)), max(0, settled))


def port_busy(hostport: str) -> bool:
    """True when something accepts TCP connections there. Sends nothing: it must not disturb it."""
    host, _, port = hostport.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=2):
            return True
    except OSError:
        return False


def _request(method: str, url: str, key: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={"X-API-Key": key})
    if data is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def clock(url: str, key: str, set_to: date | None = None) -> tuple[date, date, date]:
    """(as_of, period_start, period_end) of the source, moving its clock first when `set_to` is given."""
    if set_to is None:
        reply = _request("GET", f"{url}/v1/clock", key)
    else:
        reply = _request("PUT", f"{url}/admin/clock", key, {"as_of": set_to.isoformat()})
    return tuple(date.fromisoformat(reply[name]) for name in ("as_of", "period_start", "period_end"))  # type: ignore[return-value]


def wait_health(url: str, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=5):
                return True
        except (urllib.error.URLError, OSError):
            if time.monotonic() >= deadline:
                return False
            time.sleep(min(2.0, max(0.1, deadline - time.monotonic())))


def _main(argv: list[str]) -> int:
    command, *args = argv
    try:
        if command == "default-days":
            print(default_days())
        elif command == "settle-days":
            print(settle_days())
        elif command == "expected-settled":
            print(expected_settled(int(args[0]), settle_days()))
        elif command == "period":
            start, end = read_period(Path(args[0]))
            print(start, end)
        elif command == "plan":
            for day, moves_to in plan(date.fromisoformat(args[0]), date.fromisoformat(args[1]), int(args[2])):
                print(day, moves_to)
        elif command == "check-prefix":
            check_prefix(args[0])
        elif command == "json-get":
            print(json.load(sys.stdin)[args[0]])
        elif command == "caught-up":
            return 0 if stream_caught_up(sys.stdin.read(), float(args[0])) else 1
        elif command == "settled-days":
            print(settled_days(sys.stdin.read(), date.fromisoformat(args[0])))
        elif command == "port-busy":
            return 0 if port_busy(args[0]) else 1
        elif command == "wait-health":
            return 0 if wait_health(args[0], float(args[1])) else 1
        elif command == "clock":
            moved = date.fromisoformat(args[2]) if len(args) > 2 else None
            as_of, start, end = clock(args[0], args[1], moved)
            print(as_of, start, end)
        elif command == "url-hostport":
            url = urlsplit(args[0])
            print(f"{url.hostname}:{url.port or (443 if url.scheme == 'https' else 80)}")
        else:
            print(f"unknown command {command!r}", file=sys.stderr)
            return 2
    except (ValueError, OSError) as error:  # OSError covers URLError: the source is unreachable
        print(f"e2e: {error}", file=sys.stderr)
        return 4 if command == "settled-days" else 2
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
