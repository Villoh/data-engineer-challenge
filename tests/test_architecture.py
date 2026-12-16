import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _lint_imports(cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(Path(sys.executable).parent / "lint-imports"), "--config", str(ROOT / "pyproject.toml")],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


EXPECTED_CONTRACTS = [
    "Layers: entrypoints > application > ports > domain",
    "Inner layers never import infrastructure",
    "Infrastructure does not depend on application or entrypoints",
    "Infrastructure technologies are independent of each other",
    "Inner layers use no I/O libraries",
    "Inner layers do not read configuration",
    "The MCP SDK is confined to its entrypoint",
]


def test_hexagonal_contracts_hold():
    result = _lint_imports(ROOT)
    out = result.stdout + result.stderr
    assert result.returncode == 0, out
    # An empty configuration also exits 0: require every contract to be reported as KEPT.
    for name in EXPECTED_CONTRACTS:
        assert f"{name} KEPT" in out, f"contract not enforced: {name}\n{out}"
