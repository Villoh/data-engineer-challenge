"""run(args) of the reconcile command: wiring, printed report and exit codes."""

from __future__ import annotations

from retail.config import ConfigError
from retail.entrypoints.cli import build_parser
from retail.entrypoints.reconcile import Wiring, run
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


def test_missing_configuration_exits_two():
    def missing():
        raise ConfigError("Missing required environment variable KAFKA_BOOTSTRAP_SERVERS")

    world = World(view=[], topic=[], totals=[])

    assert run(parse(), wiring=wiring(world, topic=missing)) == 2
