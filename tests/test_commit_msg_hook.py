import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "commit-msg"
TRAILERS = "\n\nTask: X1\nAgent: lead\n"


def run_hook(tmp_path: Path, message: str) -> subprocess.CompletedProcess:
    f = tmp_path / "MSG"
    f.write_text(message)
    return subprocess.run([str(HOOK), str(f)], capture_output=True, text=True)


def test_a_conventional_message_with_trailers_passes_and_comment_lines_are_ignored(tmp_path):
    msg = "feat(ports)!: change EventStream.poll" + TRAILERS + "# Please enter the commit message\n"
    assert run_hook(tmp_path, msg).returncode == 0


@pytest.mark.parametrize(
    "message",
    [
        "update stuff" + TRAILERS,
        "feat(domain): Ends with a period." + TRAILERS,
        "feat(domain): missing trailers\n",
        "feat(domain): only task\n\nTask: D1\n",
    ],
)
def test_invalid_messages_fail(tmp_path, message):
    result = run_hook(tmp_path, message)
    assert result.returncode != 0
    assert result.stderr.strip()
