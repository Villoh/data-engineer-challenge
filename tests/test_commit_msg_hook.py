import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "commit-msg"
TRAILERS = "\n\nTask: X1\nAgent: lead\n"


def run_hook(tmp_path: Path, message: str) -> subprocess.CompletedProcess:
    f = tmp_path / "MSG"
    f.write_text(message)
    return subprocess.run([str(HOOK), str(f)], capture_output=True, text=True)


@pytest.mark.parametrize(
    "subject",
    [
        "feat(domain): parse tickets",
        "fix(api): return 400 on inverted range",
        "docs: update plan",
        "feat(ports)!: change EventStream.poll",
        "test(stream): specify republish on version bump",
    ],
)
def test_valid_messages_pass(tmp_path, subject):
    assert run_hook(tmp_path, subject + TRAILERS).returncode == 0


@pytest.mark.parametrize(
    "message",
    [
        "update stuff" + TRAILERS,
        "feature(domain): wrong type" + TRAILERS,
        "feat(domain): Ends with a period." + TRAILERS,
        "feat(domain): " + "x" * 80 + TRAILERS,
        "feat(domain): missing trailers\n",
        "feat(domain): only task\n\nTask: D1\n",
        "feat(domain): only agent\n\nAgent: domain\n",
    ],
)
def test_invalid_messages_fail(tmp_path, message):
    result = run_hook(tmp_path, message)
    assert result.returncode != 0
    assert result.stderr.strip()


def test_comment_lines_are_ignored(tmp_path):
    msg = "feat(domain): ok" + TRAILERS + "# Please enter the commit message\n"
    assert run_hook(tmp_path, msg).returncode == 0
