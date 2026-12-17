"""Harness for scripts/e2e.sh: a fake source system and stub `make`/`docker`/`uv` that log their calls.

Nothing here starts Docker, touches Snowflake or listens on a fixed port: the script runs for real and
its side effects are recorded.
"""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
API_KEY = "test-key"
# Deliberately not the dev dataset: the script must read the range from the source.
PERIOD = (date(2031, 2, 24), date(2031, 3, 20))
SECRET = "do-not-print-this-passphrase"

# The last step is far in the future so "after the clock moved" always holds for the stub.
METRICS = """# TYPE retail_stream_caught_up gauge
retail_stream_caught_up 1.0
retail_stream_last_step_timestamp_seconds 9.9e9
# TYPE retail_stream_enriched_total counter
retail_stream_enriched_total 42.0
"""


def reconcile_report(settled_until: date, checked: int) -> str:
    """What `make reconcile` prints (retail.application.reconcile.format_report), reduced to its shape."""
    return (
        "view lines: 10 (pos-a: 8)\n"
        "topic lines: 8 (messages: 8, unreadable: 0)\n"
        f"control totals checked for {checked} days\n\n"
        f"== settled days (up to {settled_until})\n"
        "lines, view against topic:\nno differences between the view and the topic\n"
        "control totals, gold against source:\nno discrepancies between the totals\n\n"
        f"== settling days (after {settled_until}): late lines are expected, not a failure\n"
        "RESULT: OK\n"
    )


def load_script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


class FakeSource:
    def __init__(self) -> None:
        self.as_of = PERIOD[0]
        self.puts: list[date] = []
        self.keys: list[str | None] = []
        source = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: object) -> None:
                pass

            def _send(self, status: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _clock(self) -> dict:
                return {
                    "as_of": source.as_of.isoformat(),
                    "period_start": PERIOD[0].isoformat(),
                    "period_end": PERIOD[1].isoformat(),
                }

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/health":
                    return self._send(200, {"status": "ok"})
                source.keys.append(self.headers.get("X-API-Key"))
                if self.headers.get("X-API-Key") != API_KEY:
                    return self._send(401, {"detail": "bad key"})
                self._send(200, self._clock())

            def do_PUT(self) -> None:  # noqa: N802
                source.keys.append(self.headers.get("X-API-Key"))
                if self.headers.get("X-API-Key") != API_KEY:
                    return self._send(401, {"detail": "bad key"})
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                source.as_of = date.fromisoformat(body["as_of"])
                source.puts.append(source.as_of)
                self._send(200, self._clock())

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@contextmanager
def fake_source() -> Iterator[FakeSource]:
    source = FakeSource()
    try:
        yield source
    finally:
        source.close()


def free_addr() -> str:
    """host:port of a port nobody listens on (so a developer's real kit never confuses the tests)."""
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{s.getsockname()[1]}"


def free_url() -> str:
    return f"http://{free_addr()}"


STUB = """#!/usr/bin/env bash
# Records the call; fails when its first argument words are listed in E2E_STUB_FAIL (comma separated).
name="$(basename "$0")"
printf '%s %s | prefix=%s groups=%s clock=%s project=%s\\n' "$name" "$*" \\
  "${SNOWFLAKE_SCHEMA_PREFIX-}" "${KAFKA_GROUP_PREFIX-}" "${SOURCE_CLOCK-}" "${COMPOSE_PROJECT_NAME-}" \\
  >> "$E2E_STUB_LOG"
IFS=',' read -ra failing <<< "${E2E_STUB_FAIL-}"
for f in "${failing[@]}"; do
  [[ -n "$f" && "$name $*" == "$f"* ]] && exit 1
done
if [[ "$name" == docker && "$*" == *exec* ]]; then cat "$E2E_STUB_METRICS"; fi
if [[ "$name $*" == "make reconcile" ]]; then cat "$E2E_STUB_REPORT"; fi
exit 0
"""


class Harness:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.bin = tmp / "bin"
        self.bin.mkdir()
        for name in ("make", "docker", "uv"):
            path = self.bin / name
            path.write_text(STUB)
            path.chmod(path.stat().st_mode | stat.S_IEXEC)
        self.log = tmp / "calls.log"
        self.log.write_text("")
        self.metrics = tmp / "metrics.txt"
        self.metrics.write_text(METRICS)
        self.report = tmp / "report.txt"
        self.report.write_text(reconcile_report(PERIOD[0] + timedelta(days=3), 9))
        self.manifest = tmp / "manifest.json"
        self.manifest.write_text(
            json.dumps({"period": {"start": PERIOD[0].isoformat(), "end": PERIOD[1].isoformat(), "days": 25}})
        )
        self.key = tmp / "rsa_key.p8"
        self.key.write_text("not a real key")
        self.key.chmod(0o600)

    def env(self, **extra: str) -> dict[str, str]:
        env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "E2E_STUB_LOG": str(self.log),
            "E2E_STUB_METRICS": str(self.metrics),
            "E2E_STUB_REPORT": str(self.report),
            "E2E_MANIFEST": str(self.manifest),
            "E2E_KAFKA_ADDR": free_addr(),
            "E2E_RUN_ID": "4242",
            "E2E_POLL_S": "0",
            "E2E_TIMEOUT_S": "20",
            "SOURCE_API_KEY": API_KEY,
            "SNOWFLAKE_ACCOUNT": "org-acct",
            "SNOWFLAKE_USER": "SVC",
            "SNOWFLAKE_ROLE": "ROLE",
            "SNOWFLAKE_WAREHOUSE": "WH",
            "SNOWFLAKE_DATABASE": "DB",
            "SNOWFLAKE_PRIVATE_KEY_PATH": str(self.key),
            "SNOWFLAKE_PRIVATE_KEY_PASSPHRASE": SECRET,
        }
        return env | extra

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPTS / "e2e.sh"), *args],
            capture_output=True,
            text=True,
            env=self.env(**env),
            cwd=ROOT,
            timeout=60,
            check=False,
        )

    def calls(self) -> list[str]:
        return [line.split(" | ")[0] for line in self.log.read_text().splitlines()]

    def raw_calls(self) -> list[str]:
        return self.log.read_text().splitlines()
