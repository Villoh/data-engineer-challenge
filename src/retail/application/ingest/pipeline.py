"""The deploy, backfill and run-day use cases.

backfill and run-day are the same integration over a range of days; run-day starts the day after the last
successful run, so a day that was skipped is picked up and a repeated run loads nothing from the source.
The source clock is only read: the source publishes day D when its clock reaches D+1.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from retail.application.ingest.kafka_loader import load_kafka_messages
from retail.application.ingest.source_loaders import (
    load_control_totals,
    load_fx_rates,
    load_pos_b_exports,
    load_store_snapshots,
)
from retail.ports.events import EventStream
from retail.ports.source import SourceClient
from retail.ports.warehouse import PipelineRun, Transformer, WarehouseWriter

log = logging.getLogger(__name__)

# The latest rate on or before a day can be older than a weekend: start the read earlier.
FX_LOOKBACK = timedelta(days=10)
ONE_DAY = timedelta(days=1)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def deploy(warehouse: WarehouseWriter, transformer: Transformer) -> None:
    """Objects first, then the models: the views exist even when bronze is still empty."""
    warehouse.ensure_objects()
    transformer.build()


def backfill(
    *,
    source: SourceClient,
    stream: EventStream,
    warehouse: WarehouseWriter,
    transformer: Transformer,
    from_date: date,
    to_date: date,
    now: Callable[[], datetime] = _utc_now,
) -> PipelineRun:
    return _integrate("backfill", source, stream, warehouse, transformer, from_date, to_date, now)


def run_day(
    *,
    source: SourceClient,
    stream: EventStream,
    warehouse: WarehouseWriter,
    transformer: Transformer,
    day: date,
    now: Callable[[], datetime] = _utc_now,
) -> PipelineRun:
    return _integrate("run-day", source, stream, warehouse, transformer, None, day, now)


def _integrate(
    kind: str,
    source: SourceClient,
    stream: EventStream,
    warehouse: WarehouseWriter,
    transformer: Transformer,
    start: date | None,  # None: resume after the last successful run
    to: date,
    now: Callable[[], datetime],
) -> PipelineRun:
    run_id, started_at = uuid.uuid4().hex, now()
    first_day = start or to  # only describes a run that failed before it knew where to start
    try:
        previous = warehouse.last_successful_run()
        clock = source.clock()
        if start is None:
            resumed_after = previous.last_business_date if previous else None
            start = resumed_after + ONE_DAY if resumed_after else clock.period_start
        first_day = start
        newest = min(to, clock.as_of - ONE_DAY)
        if newest >= start:
            load_store_snapshots(source, warehouse, start, newest)
            load_fx_rates(source, warehouse, start - FX_LOOKBACK, newest)
            load_control_totals(source, warehouse, start, newest)
            load_pos_b_exports(source, warehouse, start, newest)
        load_kafka_messages(stream, warehouse)
        transformer.build()
    except Exception:
        _record_failure(
            warehouse, PipelineRun(run_id, kind, first_day, to, None, started_at, now(), "FAILED")
        )
        raise

    integrated = [newest] if newest >= start else []
    if previous and previous.last_business_date:
        integrated.append(previous.last_business_date)  # the watermark never goes back
    run = PipelineRun(run_id, kind, start, to, max(integrated, default=None), started_at, now(), "SUCCESS")
    warehouse.record_run(run)
    log.info(
        "run finished run_id=%s kind=%s from=%s to=%s last_business_date=%s",
        run_id,
        kind,
        start,
        to,
        run.last_business_date,
    )
    return run


def _record_failure(warehouse: WarehouseWriter, run: PipelineRun) -> None:
    try:
        warehouse.record_run(run)
    except Exception:
        # Best effort: the error that failed the run must surface, not this one.
        log.exception("could not record the failed run run_id=%s", run.run_id)
