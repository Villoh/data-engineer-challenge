"""run(args) of the reconcile command: wiring, printed report and exit codes."""

from __future__ import annotations

import pytest

from retail.config import ConfigError
from retail.ports.source import SourceUnavailableError
from retail.presentation.cli import build_parser
from retail.presentation.reconcile import Wiring, run
from tests.application.reconcile.test_reconcile import POS_A, World, day, line, total


def parse(*argv: str):
    return build_parser().parse_args(["reconcile", *argv])


def wiring(world: World, **overrides) -> Wiring:
    parts = {
        "sales_lines": lambda: world.reader,
        "topic": lambda: world.stream,
        "source": lambda: world.source,
    }
    return Wiring(**{**parts, **overrides})


class Closing:
    def __init__(self, inner) -> None:
        self._inner, self.closed = inner, 0

    def close(self) -> None:
        self.closed += 1

    def __getattr__(self, name):
        return getattr(self._inner, name)


def test_a_clean_reconciliation_prints_the_report_and_exits_zero(capsys):
    both = line("A-1", day(10))
    world = World(view=[both], topic=[both], totals=[total(POS_A, day(10))])

    assert run(parse(), wiring=wiring(world)) == 0

    assert "RESULT: OK" in capsys.readouterr().out


def test_a_difference_exits_one(capsys):
    world = World(view=[line("A-1", day(10))], topic=[], totals=[])

    assert run(parse(), wiring=wiring(world)) == 1

    out = capsys.readouterr().out
    assert "lines only in view: 1" in out
    assert "RESULT: FAILED" in out


def test_settle_days_comes_from_the_arguments(capsys):
    world = World(view=[line("A-1", day(18))], topic=[line("A-2", day(18))], totals=[])

    assert run(parse(), wiring=wiring(world)) == 0  # the default window of 6 days
    assert run(parse("--settle-days", "1"), wiring=wiring(world)) == 1


def test_both_the_warehouse_session_and_the_consumer_are_closed(capsys):
    both = line("A-1", day(10))
    world = World(view=[both], topic=[both], totals=[])
    reader, stream = Closing(world.reader), Closing(world.stream)

    run(parse(), wiring=wiring(world, sales_lines=lambda: reader, topic=lambda: stream))

    assert (reader.closed, stream.closed) == (1, 1)


def test_an_unavailable_source_exits_one_and_still_closes(capsys):
    world = World(view=[], topic=[], totals=[])
    world.source.clock = lambda: (_ for _ in ()).throw(SourceUnavailableError("down"))
    reader = Closing(world.reader)

    assert run(parse(), wiring=wiring(world, sales_lines=lambda: reader)) == 1
    assert reader.closed == 1


def test_missing_configuration_exits_two():
    def missing():
        raise ConfigError("Missing required environment variable KAFKA_BOOTSTRAP_SERVERS")

    world = World(view=[], topic=[], totals=[])

    assert run(parse(), wiring=wiring(world, topic=missing)) == 2


def test_reconcile_is_known_to_the_command_line():
    assert parse("--settle-days", "3").settle_days == 3
    with pytest.raises(SystemExit):
        build_parser().parse_args(["reconcile", "--settle-days", "x"])
