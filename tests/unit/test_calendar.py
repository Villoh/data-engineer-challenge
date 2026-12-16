from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from retail.domain.calendar import business_date
from retail.domain.tickets import parse_ticket

from tests.unit.fixtures import store_timezone, ticket_message


def fixture_business_date(case: str) -> date:
    lines = parse_ticket(ticket_message(case))
    assert isinstance(lines, list)
    line = lines[0]
    return business_date(line.event_ts, store_timezone(line.store_code))


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("midnight_mx", date(2026, 10, 1)),  # 02:20 UTC is 20:20 the evening before in Mexico (UTC-6)
        ("midnight_es_summer", date(2026, 10, 7)),  # 22:51 UTC is 00:51 next day in CEST (UTC+2)
        ("midnight_es_winter", date(2026, 10, 28)),  # 23:14 UTC is 00:14 next day in CET (UTC+1)
    ],
)
def test_the_business_date_is_the_local_date_of_the_store_not_the_utc_date(case, expected):
    assert fixture_business_date(case) == expected


@pytest.mark.parametrize(
    ("instant", "tz", "expected"),
    [
        (datetime(2026, 10, 27, 22, 59, tzinfo=UTC), "Europe/Madrid", date(2026, 10, 27)),  # CET: 23:59
        (datetime(2026, 10, 27, 23, 0, tzinfo=UTC), "Europe/Madrid", date(2026, 10, 28)),  # CET: 00:00
        (datetime(2026, 10, 24, 21, 59, tzinfo=UTC), "Europe/Madrid", date(2026, 10, 24)),  # CEST: 23:59
        (datetime(2026, 10, 24, 22, 0, tzinfo=UTC), "Europe/Madrid", date(2026, 10, 25)),  # CEST: 00:00
        (datetime(2026, 10, 25, 22, 59, tzinfo=UTC), "Europe/Madrid", date(2026, 10, 25)),  # DST ended 01:00Z
        (datetime(2026, 10, 25, 23, 0, tzinfo=UTC), "Europe/Madrid", date(2026, 10, 26)),
        (datetime(2026, 10, 1, 5, 59, tzinfo=UTC), "America/Mexico_City", date(2026, 9, 30)),
        (datetime(2026, 10, 1, 6, 0, tzinfo=UTC), "America/Mexico_City", date(2026, 10, 1)),
        (datetime(2026, 10, 1, 12, 0, tzinfo=UTC), "UTC", date(2026, 10, 1)),
    ],
)
def test_the_local_day_changes_exactly_at_local_midnight(instant, tz, expected):
    assert business_date(instant, tz) == expected


def test_the_instant_is_what_counts_not_the_offset_it_is_written_in():
    plus_two = datetime(2026, 10, 7, 0, 51, tzinfo=timezone(timedelta(hours=2)))
    assert business_date(plus_two, "America/Mexico_City") == date(2026, 10, 6)


def test_a_naive_timestamp_is_refused_instead_of_guessing_its_zone():
    with pytest.raises(ValueError, match="timezone"):
        business_date(datetime(2026, 10, 1, 12, 0), "Europe/Madrid")
