"""The evaluator's environment must win over a .env that was copied from .env.example."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(
    not (ROOT / "Makefile").exists() or shutil.which("make") is None,
    reason="needs the Makefile and make (not in the dev image)",
)


def test_environment_variable_beats_dotenv(tmp_path: Path) -> None:
    (tmp_path / "Makefile").write_text(
        (ROOT / "Makefile").read_text() + "\nshow-url:\n\t@echo $(SOURCE_BASE_URL)\n"
    )
    (tmp_path / ".env").write_text("SOURCE_BASE_URL=http://from-dotenv:3001\n")

    result = subprocess.run(
        ["make", "show-url"],
        cwd=tmp_path,
        env={"PATH": os.environ["PATH"], "SOURCE_BASE_URL": "http://from-evaluator:3001"},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.stdout.strip() == "http://from-evaluator:3001"
