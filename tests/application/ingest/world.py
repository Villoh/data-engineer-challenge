"""A faked world for the pipeline and CLI tests: every port backed by fixtures, all calls in one trace.

The source clock is on 2026-10-07, so Oct 6 is the newest published day.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import count

from retail.domain.models import ControlTotal
from retail.ports.events import EventStream
from retail.ports.warehouse import Transformer
from tests.application.ingest.helpers import envelopes, export, fixture_fx, fixture_snapshots, publish
from tests.application.ingest.memory_warehouse import InMemoryWarehouse
from tests.fakes.bus import InMemoryBus
from tests.fakes.source import FakeSource

TOPICS = ["pos-a.tickets", "catalog.products"]
START_OF_TIME = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)


def d(day: int) -> date:
    return date(2026, 10, day)


def ticking():
    """A clock that advances one second per reading."""
    ticks = count()
    return lambda: START_OF_TIME + timedelta(seconds=next(ticks))


class Boom(RuntimeError):
    pass


class RecordingSource(FakeSource):
    """The fake source, noting every call in a trace shared with the other fakes."""

    def __init__(self, trace, **kwargs) -> None:
        super().__init__(**kwargs)
        self.trace = trace
        self.fail: Exception | None = None

    def store_snapshot(self, day):
        self.trace.append(("stores", (day,)))
        return super().store_snapshot(day)

    def fx_rates(self, start, end):
        self.trace.append(("fx", (start, end)))
        return super().fx_rates(start, end)

    def control_totals(self, day):
        self.trace.append(("totals", (day,)))
        return super().control_totals(day)

    def list_exports(self, start, end):
        self.trace.append(("exports", (start, end)))
        if self.fail:
            raise self.fail
        return super().list_exports(start, end)

    def download_export(self, export):
        self.trace.append(("exports", (export.file,)))
        return super().download_export(export)


class RecordingStream(EventStream):
    def __init__(self, inner, trace) -> None:
        self._inner, self._trace = inner, trace
        self.closed = False

    def poll(self, *args, **kwargs):
        self._trace.append(("kafka", ()))
        return self._inner.poll(*args, **kwargs)

    def commit(self) -> None:
        self._inner.commit()

    def caught_up(self) -> bool:
        return self._inner.caught_up()

    def close(self) -> None:
        self.closed = True


class RecordingWarehouse(InMemoryWarehouse):
    def __init__(self, trace) -> None:
        super().__init__()
        self.trace = trace
        self.fail_record = False
        self.closed = 0

    def close(self) -> None:
        self.closed += 1

    def ensure_objects(self) -> None:
        self.trace.append(("ensure", ()))

    def record_run(self, run) -> None:
        self.trace.append(("record", (run.status,)))
        if self.fail_record:
            raise RuntimeError("snowflake is down")
        super().record_run(run)


class RecordingTransformer(Transformer):
    def __init__(self, trace) -> None:
        self.trace = trace
        self.fail: Exception | None = None
        self.builds = 0

    def build(self) -> None:
        self.builds += 1
        self.trace.append(("build", ()))
        if self.fail:
            raise self.fail


class World:
    def __init__(self) -> None:
        self.trace: list[tuple[str, tuple]] = []
        before = export("2026-10-06.csv.gz", "export_before_v42.csv", d(6))
        after = export("2026-10-14.csv.gz", "export_after_v42.csv", d(14))
        totals = {
            d(n): [ControlTotal("ES-BCN-001", d(n), "EUR", 1, 1, Decimal("10.00"), 0, Decimal("0.00"))]
            for n in range(1, 20)
        }
        self.source = RecordingSource(
            self.trace,
            as_of=d(7),
            snapshots=fixture_snapshots(),
            fx=fixture_fx(),
            control_totals=totals,
            exports=[before[0], after[0]],
            export_payloads={before[0].file: before[1], after[0].file: after[1]},
        )
        self.bus = InMemoryBus()
        for topic, path in (
            ("pos-a.tickets", "pos_a/tickets.jsonl"),
            ("catalog.products", "catalog/changes.jsonl"),
        ):
            for envelope in envelopes(path):
                publish(self.bus, topic, envelope)
        self.stream = RecordingStream(self.bus.consumer(TOPICS, "ingest"), self.trace)
        self.warehouse = RecordingWarehouse(self.trace)
        self.transformer = RecordingTransformer(self.trace)

    @property
    def deps(self) -> dict:
        return {
            "source": self.source,
            "stream": self.stream,
            "warehouse": self.warehouse,
            "transformer": self.transformer,
        }

    def steps(self) -> list[str]:
        """The names of the calls made so far, consecutive repeats collapsed."""
        names = [name for name, _ in self.trace]
        return [name for i, name in enumerate(names) if i == 0 or names[i - 1] != name]

    def asked(self, name: str) -> list[tuple]:
        return [args for n, args in self.trace if n == name]

    def days_asked(self, name: str) -> list[date]:
        return [args[0] for args in self.asked(name)]
