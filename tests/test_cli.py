from datetime import date

import pytest

from retail.entrypoints.cli import build_parser, main


def test_backfill_and_run_day_parse_iso_dates():
    args = build_parser().parse_args(["backfill", "--from", "2026-10-01", "--to", "2026-10-20"])
    assert (args.command, args.from_, args.to) == ("backfill", date(2026, 10, 1), date(2026, 10, 20))
    assert build_parser().parse_args(["run-day", "--date", "2026-10-21"]).date == date(2026, 10, 21)


@pytest.mark.parametrize(
    "argv",
    [["run-day", "--date", "21/10/2026"], ["backfill", "--from", "2026-10-20", "--to", "2026-10-01"]],
)
def test_a_bad_date_or_inverted_range_is_a_usage_error(argv):
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert e.value.code == 2


def test_command_without_handler_fails_clearly(capsys):
    assert main(["deploy"], handlers={}) == 2
    assert "deploy" in capsys.readouterr().err


def test_handler_receives_args_and_its_exit_code_is_returned():
    assert main(["stream"], handlers={"stream": lambda args: 7 if args.command == "stream" else 0}) == 7


def test_a_command_resolves_to_its_entrypoint():
    from retail.entrypoints import cli, mcp

    assert cli._load_handler("mcp") is mcp.run
