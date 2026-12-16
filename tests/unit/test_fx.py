from datetime import date
from decimal import Decimal

from retail.domain.calendar import business_date
from retail.domain.fx import rate_as_of
from retail.domain.tickets import parse_ticket

from retail.domain.models import FxRate
from tests.unit.fixtures import fx_rates, store_timezone, ticket_message

FRIDAY, MONDAY = date(2026, 10, 2), date(2026, 10, 5)
RATES = [
    FxRate(FRIDAY, "GBP", Decimal("0.8700")),
    FxRate(FRIDAY, "MXN", Decimal("20.1000")),
    FxRate(MONDAY, "GBP", Decimal("0.8800")),
    FxRate(MONDAY, "MXN", Decimal("20.2000")),
]


def test_eur_is_one_without_any_published_rate():
    assert rate_as_of("EUR", date(2026, 10, 3), []) == Decimal(1)


def test_a_rate_published_on_the_day_is_used():
    assert rate_as_of("GBP", MONDAY, RATES) == Decimal("0.8800")


def test_a_weekend_day_uses_the_last_published_rate_before_it():
    assert rate_as_of("MXN", date(2026, 10, 3), RATES) == Decimal("20.1000")
    assert rate_as_of("MXN", date(2026, 10, 4), RATES) == Decimal("20.1000")


def test_a_rate_published_after_the_day_is_never_used():
    assert rate_as_of("GBP", FRIDAY, RATES) == Decimal("0.8700")


def test_the_latest_rate_wins_whatever_the_input_order():
    assert rate_as_of("GBP", date(2026, 10, 9), list(reversed(RATES))) == Decimal("0.8800")


def test_there_is_no_rate_before_the_first_published_one():
    assert rate_as_of("GBP", date(2026, 10, 1), RATES) is None


def test_a_currency_without_rates_has_none():
    assert rate_as_of("USD", MONDAY, RATES) is None


def test_each_currency_uses_its_own_rates():
    assert rate_as_of("GBP", MONDAY, RATES) != rate_as_of("MXN", MONDAY, RATES)


def test_a_saturday_sale_in_mexico_uses_the_friday_rate_of_the_published_list():
    (line, *_) = parse_ticket(ticket_message("sale_saturday_mx"))
    day = business_date(line.event_ts, store_timezone(line.store_code))
    rates = fx_rates()
    assert day.weekday() == 5
    assert not any(r.rate_date == day for r in rates)
    friday = next(r for r in rates if r.currency == line.currency and r.rate_date == date(2026, 10, 2))
    assert rate_as_of(line.currency, day, rates) == friday.units_per_eur
