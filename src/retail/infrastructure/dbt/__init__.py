"""Transformer that rebuilds silver and gold by running the dbt project in a subprocess.

A subprocess instead of dbt's Python API: dbt documents the API as not stable, and a crash or a stuck
adapter then cannot take the job down with it. Credentials reach dbt through the environment
(dbt/profiles.yml reads SNOWFLAKE_*), so nothing is passed on the command line.
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from retail.ports.warehouse import Transformer

log = logging.getLogger(__name__)

# <repo>/dbt in a checkout and <image>/dbt in the image: the package is installed editable.
DEFAULT_PROJECT_DIR = Path(__file__).resolve().parents[4] / "dbt"
OUTPUT_TAIL_LINES = 40

Run = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


class DbtRunError(RuntimeError):
    pass


def _subprocess_run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, check=False)


class DbtTransformer(Transformer):
    def __init__(
        self,
        project_dir: Path = DEFAULT_PROJECT_DIR,
        *,
        run: Run = _subprocess_run,
        full_refresh: bool = False,
        lookback_hours: int = 6,
    ) -> None:
        self.project_dir = project_dir
        self.full_refresh = full_refresh
        self._lookback_hours = lookback_hours
        self._run = run

    def build(self) -> None:
        """`dbt run` only: the models are rebuilt, the tests belong to the dbt module's own checks."""
        # The project directory may be read-only (the image) and must stay free of dbt's artefacts.
        with tempfile.TemporaryDirectory(prefix="dbt-") as scratch:
            argv = [
                "dbt",
                "run",
                "--project-dir",
                str(self.project_dir),
                "--profiles-dir",
                str(self.project_dir),
                "--target-path",
                f"{scratch}/target",
                "--log-path",
                f"{scratch}/logs",
                "--vars",
                json.dumps({"incremental_lookback_hours": self._lookback_hours}),
            ]
            if self.full_refresh:
                argv.append("--full-refresh")
            try:
                result = self._run(argv)
            except FileNotFoundError as error:
                raise DbtRunError(f"dbt executable not found: {error}") from error
        if result.returncode != 0:
            tail = "\n".join((result.stdout + "\n" + result.stderr).strip().splitlines()[-OUTPUT_TAIL_LINES:])
            raise DbtRunError(f"dbt run failed with exit code {result.returncode}:\n{tail}")
        log.info("dbt run finished project=%s", self.project_dir)
