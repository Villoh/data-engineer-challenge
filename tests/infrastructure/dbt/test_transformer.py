"""DbtTransformer with a fake dbt invocation: the command it builds and the error it raises."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from retail.infrastructure.dbt import DEFAULT_PROJECT_DIR, DbtRunError, DbtTransformer


def completed(code: int, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=stdout, stderr=stderr)


def test_build_runs_dbt_run_on_the_project_and_nothing_else(tmp_path):
    calls: list[list[str]] = []

    def fake_dbt(argv):
        calls.append(argv)
        return completed(0, "Completed successfully")

    DbtTransformer(tmp_path, run=fake_dbt).build()

    (argv,) = calls
    assert argv[1] == "run"
    assert argv[argv.index("--project-dir") + 1] == str(tmp_path)
    assert argv[argv.index("--profiles-dir") + 1] == str(tmp_path)
    assert not {"test", "build", "seed", "snapshot"} & set(argv)  # `dbt test` is run apart from the build


def test_artefacts_and_logs_go_to_a_scratch_directory_that_is_removed_afterwards(tmp_path):
    seen: list[Path] = []

    def fake_dbt(argv):
        target = Path(argv[argv.index("--target-path") + 1])
        logs = Path(argv[argv.index("--log-path") + 1])
        target.mkdir(parents=True)
        seen.extend([target, logs])
        return completed(0)

    DbtTransformer(tmp_path, run=fake_dbt).build()

    target, logs = seen
    assert not target.is_relative_to(tmp_path)  # the project directory stays clean (it may be read-only)
    assert not logs.is_relative_to(tmp_path)
    assert not target.exists()


def test_a_failing_run_raises_with_the_tail_of_the_output(tmp_path):
    output = "\n".join(f"log line {i}" for i in range(300))

    with pytest.raises(DbtRunError) as raised:
        DbtTransformer(
            tmp_path, run=lambda argv: completed(1, output, "Database Error in model stg_x")
        ).build()

    message = str(raised.value)
    assert "exit code 1" in message
    assert "log line 299" in message
    assert "Database Error in model stg_x" in message
    assert "log line 0\n" not in message  # only the tail, not 300 lines


def test_a_missing_dbt_executable_is_reported_clearly(tmp_path):
    def missing(argv):
        raise FileNotFoundError(argv[0])

    with pytest.raises(DbtRunError, match="dbt executable"):
        DbtTransformer(tmp_path, run=missing).build()


def test_the_default_project_is_the_dbt_directory_of_the_repository():
    assert (DEFAULT_PROJECT_DIR / "dbt_project.yml").exists()
    assert DbtTransformer().project_dir == DEFAULT_PROJECT_DIR


def argv_of(**options) -> list[str]:
    calls: list[list[str]] = []
    DbtTransformer(Path("/p"), run=lambda argv: calls.append(argv) or completed(0), **options).build()
    return calls[0]


def test_the_transformer_is_incremental_unless_told_otherwise_and_carries_the_lookback_as_a_dbt_var():
    argv = argv_of()
    assert "--full-refresh" not in argv
    assert json.loads(argv[argv.index("--vars") + 1]) == {"incremental_lookback_hours": 6}


def test_a_full_refresh_rebuilds_every_incremental_model_from_scratch():
    assert "--full-refresh" in argv_of(full_refresh=True)


def test_the_lookback_can_be_changed():
    argv = argv_of(lookback_hours=24)
    assert json.loads(argv[argv.index("--vars") + 1]) == {"incremental_lookback_hours": 24}


def test_the_transformer_says_which_mode_it_runs_in():
    assert DbtTransformer(Path("/p")).full_refresh is False
    assert DbtTransformer(Path("/p"), full_refresh=True).full_refresh is True
