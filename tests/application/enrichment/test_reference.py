"""The reference data the stream keeps in memory: stores and FX from the source, following its clock."""

from datetime import date

import pytest

from retail.application.enrichment.reference import ReferenceFeed
from retail.ports.source import SourceUnavailableError
from tests.application.enrichment.support import FakeTime, SpySource

BCN = "ES-BCN-001"  # its region changes on 2026-10-19


def feed_for(source: SpySource, time: FakeTime) -> ReferenceFeed:
    return ReferenceFeed(source, refresh_every_s=5.0, now=time)


def test_load_builds_the_store_timeline_from_every_published_snapshot():
    source = SpySource(as_of=date(2026, 10, 21))
    feed = feed_for(source, FakeTime())

    feed.load()

    assert feed.as_of == date(2026, 10, 21)
    versions = feed.data.stores[BCN]
    assert [v.valid_from for v in versions][-1] == date(2026, 10, 19)
    assert {date(2026, 10, 1), date(2026, 10, 20)} <= set(source.snapshot_days)


def test_load_fails_when_the_source_is_down_because_starting_without_stores_would_reject_every_ticket():
    source = SpySource()
    source.unavailable = True
    with pytest.raises(SourceUnavailableError):
        feed_for(source, FakeTime()).load()


def test_refresh_reloads_when_the_clock_moved_and_replaces_the_reference_data():
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 19))
    feed = feed_for(source, time)
    feed.load()
    before = feed.data
    assert len(before.stores[BCN]) == 1

    source.as_of = date(2026, 10, 21)
    time.advance(5)

    assert feed.refresh() is True
    assert feed.data is not before
    assert len(feed.data.stores[BCN]) == 2
    assert feed.as_of == date(2026, 10, 21)
    assert feed.data.products is before.products  # the catalog timeline is updated in place


def test_refresh_survives_an_outage_and_catches_up_on_the_next_try():
    time, source = FakeTime(), SpySource(as_of=date(2026, 10, 19))
    feed = feed_for(source, time)
    feed.load()
    before = feed.data

    source.as_of = date(2026, 10, 21)
    source.unavailable = True
    time.advance(5)
    assert feed.refresh() is False
    assert feed.data is before

    source.unavailable = False
    time.advance(5)
    assert feed.refresh() is True
    assert feed.data.stores[BCN][-1].valid_from == date(2026, 10, 19)


def test_load_stops_at_the_first_day_the_source_has_not_published_without_failing():
    source = SpySource(as_of=date(2026, 10, 21))
    del source.snapshots[date(2026, 10, 5)]
    feed = feed_for(source, FakeTime())

    feed.load()

    assert len(feed.data.stores[BCN]) == 1  # the 10-19 change was never reached
