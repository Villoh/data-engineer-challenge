from datetime import UTC, datetime
from decimal import Decimal

from retail.domain.tickets import parse_ticket
from retail.domain.versioning import latest_versions

from tests.unit.fixtures import make_line, ticket_messages


def at(day: int) -> datetime:
    return datetime(2026, 10, day, 2, 0, tzinfo=UTC)


def test_the_highest_version_wins_whatever_the_arrival_order():
    v1 = make_line(version=1, net_amount_local=Decimal("10.00"))
    v2 = make_line(version=2, net_amount_local=Decimal("12.00"))
    assert latest_versions([v1, v2]) == [v2]
    assert latest_versions([v2, v1]) == [v2]


def test_a_tie_on_version_is_broken_by_the_latest_exported_at():
    older = make_line(version=2, exported_at=at(2), net_amount_local=Decimal("10.00"))
    newer = make_line(version=2, exported_at=at(3), net_amount_local=Decimal("11.00"))
    assert latest_versions([newer, older]) == [newer]
    assert latest_versions([older, newer]) == [newer]


def test_a_higher_version_beats_a_later_exported_at():
    v2_early = make_line(version=2, exported_at=at(2))
    v1_late = make_line(version=1, exported_at=at(9))
    assert latest_versions([v1_late, v2_early]) == [v2_early]


def test_a_redelivered_duplicate_collapses_to_one_line():
    line = make_line()
    assert latest_versions([line, line, line]) == [line]


def test_lines_are_keyed_by_ticket_and_line_number():
    lines = [
        make_line(ticket_id="T-1", line_no=1),
        make_line(ticket_id="T-1", line_no=2),
        make_line(ticket_id="T-2", line_no=1),
    ]
    assert latest_versions(lines) == lines


def test_each_line_of_a_ticket_keeps_its_own_latest_version():
    first_v1 = make_line(line_no=1, version=1)
    first_v2 = make_line(line_no=1, version=2)
    second_v1 = make_line(line_no=2, version=1)
    assert latest_versions([first_v1, second_v1, first_v2]) == [first_v2, second_v1]


def test_no_lines_give_no_lines():
    assert latest_versions([]) == []


def test_a_v2_correction_published_after_v1_replaces_its_amount():
    parsed = [line for raw in ticket_messages("correction_v2") for line in parse_ticket_lines(raw)]
    assert len(parsed) == 2
    (current,) = latest_versions(parsed)
    assert current.version == 2
    assert current.net_amount_local == Decimal("688.79")


def test_a_redelivered_fixture_ticket_collapses_to_one_line():
    parsed = [line for raw in ticket_messages("redelivery_same_version") for line in parse_ticket_lines(raw)]
    assert len(parsed) == 2
    (current,) = latest_versions(parsed)
    assert current.exported_at == max(line.exported_at for line in parsed)


def parse_ticket_lines(raw: str):
    result = parse_ticket(raw)
    assert isinstance(result, list), result
    return result
