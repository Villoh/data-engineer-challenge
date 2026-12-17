from datetime import date

import pytest

from retail.entrypoints.cli import build_parser, main


def test_backfill_parses_iso_dates():
    args = build_parser().parse_args(["backfill", "--from", "2026-10-01", "--to", "2026-10-20"])
    assert (args.command, args.from_, args.to) == ("backfill", date(2026, 10, 1), date(2026, 10, 20))


def test_run_day_parses_date():
    assert build_parser().parse_args(["run-day", "--date", "2026-10-21"]).date == date(2026, 10, 21)


def test_invalid_date_is_a_usage_error():
    with pytest.raises(SystemExit) as e:
        build_parser().parse_args(["run-day", "--date", "21/10/2026"])
    assert e.value.code == 2


def test_backfill_rejects_inverted_range():
    with pytest.raises(SystemExit) as e:
        main(["backfill", "--from", "2026-10-20", "--to", "2026-10-01"])
    assert e.value.code == 2


def test_command_without_handler_fails_clearly(capsys):
    assert main(["deploy"], handlers={}) == 2
    assert "deploy" in capsys.readouterr().err


def test_handler_receives_args_and_its_exit_code_is_returned():
    seen = {}

    def handler(args):
        seen["cmd"] = args.command
        return 0

    assert main(["stream"], handlers={"stream": handler}) == 0
    assert seen == {"cmd": "stream"}


def test_mcp_subcommand_is_dispatched():
    seen = []

    assert main(["mcp"], handlers={"mcp": lambda args: seen.append(args.command) or 0}) == 0
    assert seen == ["mcp"]


def test_mcp_subcommand_resolves_to_its_entrypoint():
    from retail.entrypoints import cli, mcp

    assert cli._load_handler("mcp") is mcp.run
