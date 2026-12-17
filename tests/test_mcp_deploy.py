"""`make mcp` and `make stop` as the contract asks: :7000 in the background, stopped with the rest."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    path = ROOT / name
    if not path.exists():  # the `make test` image carries the tests but neither the Makefile nor compose
        pytest.skip(f"{name} is not in this environment")
    return path.read_text()


@pytest.fixture
def services():
    return yaml.safe_load(_read("compose.app.yaml"))["services"]


@pytest.fixture
def makefile():
    return _read("Makefile")


def recipe(makefile: str, target: str) -> list[str]:
    block = re.search(rf"^{target}:[^\n]*\n((?:\t[^\n]*\n)*)", makefile, re.MULTILINE)
    assert block, f"no Makefile target {target}"
    return [line.strip() for line in block.group(1).splitlines()]


def test_the_mcp_service_runs_the_mcp_command_on_7000(services):
    mcp = services["mcp"]

    assert mcp["command"] == ["mcp"]
    assert mcp["ports"] == ["7000:7000"]
    assert mcp["restart"] == "unless-stopped"


def test_it_is_the_same_image_environment_and_key_as_the_api(services):
    mcp, api = services["mcp"], services["api"]

    assert (mcp["image"], mcp["build"]) == (api["image"], api["build"])
    assert api["environment"].items() <= mcp["environment"].items()  # same variables, plus its own
    assert mcp["volumes"] == api["volumes"]
    assert mcp["extra_hosts"] == api["extra_hosts"]


def test_the_extra_allowed_hosts_reach_the_container(services):
    assert "MCP_ALLOWED_HOSTS" in services["mcp"]["environment"]


def test_the_healthcheck_probes_the_health_route_on_7000(services):
    check = services["mcp"]["healthcheck"]

    assert "localhost:7000/health" in " ".join(check["test"])
    assert check["retries"] >= 1


def test_make_mcp_waits_for_the_healthcheck_and_checks_the_key_like_api(makefile):
    assert "check-key" in re.search(r"^mcp:([^\n#]*)", makefile, re.MULTILINE).group(1)
    assert recipe(makefile, "mcp") == ["$(APP) up -d --build --wait mcp"]


def test_make_stop_takes_the_whole_project_down(makefile):
    assert "down --remove-orphans" in " ".join(recipe(makefile, "stop"))
