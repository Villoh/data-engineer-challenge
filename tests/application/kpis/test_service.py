import threading
from datetime import date, timedelta
from decimal import Decimal

import pytest

from retail.application.kpis import InvalidParams, KpiService, ReadModelUnavailable, StoreNotFound
from tests.application.kpis.fake_read_model import (
    BCN,
    D1,
    D2,
    D3,
    D4,
    LOADED_AT,
    LON,
    MAD,
    FakeKpiReadModel,
    model_day,
    store_day,
)

D = Decimal


def loaded(read_model: FakeKpiReadModel | None = None) -> KpiService:
    service = KpiService(read_model or FakeKpiReadModel())
    service.refresh()
    return service


class TestCountryDaily:
    def test_lists_every_date_ascending_and_pads_days_without_activity(self):
        result = loaded().country_daily("ES", D1, D4)

        assert [d.date for d in result.days] == [D1, D2, D3, D4]
        assert [d.has_data for d in result.days] == [True, True, False, False]
        empty = result.days[2]
        assert (empty.tickets, empty.sales_units, empty.sales_net_eur, empty.returns_net_eur) == (0, 0, 0, 0)

    def test_adds_up_the_stores_of_the_country_only(self):
        day = loaded().country_daily("ES", D1, D1).days[0]

        assert (day.tickets, day.sales_units) == (4, 7)  # MAD 3 + BCN 1 tickets; GB excluded
        assert day.sales_net_eur == D("130.00")
        assert day.returns_net_eur == D("10.00")

    def test_totals_add_up_the_days(self):
        totals = loaded().country_daily("ES", D1, D4).totals

        assert (totals.tickets, totals.sales_units) == (6, 11)
        assert totals.sales_net_eur == D("180.50")
        assert totals.returns_net_eur == D("10.00")

    def test_uses_eur_amounts_for_a_foreign_currency_country(self):
        totals = loaded().country_daily("GB", D1, D1).totals

        assert totals.sales_net_eur == D("230.00")

    def test_country_without_stores_is_all_padding(self):
        result = loaded().country_daily("PT", D1, D2)

        assert [d.has_data for d in result.days] == [False, False]
        assert result.totals.sales_net_eur == 0

    def test_a_single_day_range_is_valid(self):
        assert len(loaded().country_daily("ES", D1, D1).days) == 1

    def test_amounts_round_half_up_to_two_decimals(self):
        rows = [store_day("ES-MAD-001", D1, tickets=1, sales_net_eur=D("10.005"), returns_net_eur=D("0.004"))]
        service = loaded(FakeKpiReadModel(store_days=rows))

        day = service.country_daily("ES", D1, D1).days[0]

        assert (day.sales_net_eur, day.returns_net_eur) == (D("10.01"), D("0.00"))

    def test_ignores_aggregates_of_unknown_stores(self):
        rows = [store_day("XX-GHOST-001", D1, tickets=9, sales_net_eur=D("999"))]

        assert loaded(FakeKpiReadModel(store_days=rows)).country_daily("ES", D1, D1).totals.tickets == 0


class TestStoreKpis:
    def test_reports_local_currency_and_eur_with_store_attributes(self):
        result = loaded().store_kpis("GB-LON-001", D1, D1)

        assert result.store == LON
        day = result.days[0]
        assert (day.sales_net_local, day.sales_net_eur) == (D("200.00"), D("230.00"))
        assert (day.returns_units, day.returns_net_local) == (2, D("20.00"))

    def test_pads_days_without_activity(self):
        result = loaded().store_kpis("ES-BCN-001", D1, D2)

        assert [d.has_data for d in result.days] == [True, False]
        assert result.days[1].sales_units == 0

    def test_totals_and_returns_rate_with_four_decimals(self):
        rows = [
            store_day("ES-MAD-001", D1, sales_units=3, returns_units=1),
            store_day("ES-MAD-001", D2, sales_units=0, returns_units=0),
        ]
        totals = loaded(FakeKpiReadModel(store_days=rows)).store_kpis("ES-MAD-001", D1, D2).totals

        assert (totals.sales_units, totals.returns_units) == (3, 1)
        assert totals.returns_rate == D("0.3333")

    def test_returns_rate_is_none_without_sales(self):
        totals = loaded().store_kpis("ES-MAD-001", D3, D4).totals

        assert totals.returns_rate is None

    def test_unknown_store(self):
        with pytest.raises(StoreNotFound):
            loaded().store_kpis("ES-NOPE-999", D1, D2)

    def test_store_without_aggregates_is_known(self):
        service = loaded(FakeKpiReadModel(store_days=[]))

        assert service.store_kpis("ES-MAD-001", D1, D1).days[0].has_data is False


class TestTopProducts:
    def test_groups_by_model_across_days_and_ranks(self):
        items = loaded().top_products("ES", D1, D2, limit=10)

        assert [(i.rank, i.model_code, i.units, i.sales_net_eur) for i in items] == [
            (1, "M1", 8, D("160.00")),
            (2, "M2", 2, D("160.00")),
            (3, "M3", 1, D("160.00")),
        ]

    def test_ties_break_by_model_code_ascending(self):
        items = loaded().top_products("ES", D1, D2, limit=10)

        assert [i.model_code for i in items][1:] == ["M2", "M3"]

    def test_family_is_the_current_one(self):
        first = loaded().top_products("ES", D1, D2, limit=1)[0]

        assert (first.model_name, first.family) == ("Camisa", "CAMISAS")

    def test_limit_truncates(self):
        assert [i.model_code for i in loaded().top_products("ES", D1, D2, limit=2)] == ["M1", "M2"]

    def test_only_counts_the_requested_range(self):
        items = loaded().top_products("ES", D2, D2, limit=10)

        assert [(i.model_code, i.units) for i in items] == [("M3", 1), ("M1", 3)]

    def test_scoped_to_the_country(self):
        items = loaded().top_products("GB", D1, D2, limit=10)

        assert [(i.model_code, i.units) for i in items] == [("M1", 6)]

    def test_empty_when_nothing_sold(self):
        assert loaded().top_products("ES", D3, D4, limit=10) == []

    def test_rounds_the_sum_half_up(self):
        rows = [model_day("ES", "M1", D1, 1, "0.005"), model_day("ES", "M1", D2, 1, "0.004")]
        service = loaded(FakeKpiReadModel(model_days=rows))

        assert service.top_products("ES", D1, D2, limit=1)[0].sales_net_eur == D("0.01")


class TestStores:
    def test_sorted_by_store_code(self):
        assert loaded().stores() == [BCN, MAD, LON]

    def test_filtered_by_country(self):
        assert loaded().stores("GB") == [LON]


class TestPeriodRules:
    def test_from_after_to(self):
        with pytest.raises(InvalidParams, match="from"):
            loaded().country_daily("ES", D2, D1)

    def test_92_days_is_the_maximum(self):
        assert len(loaded().country_daily("ES", D1, D1 + timedelta(days=91)).days) == 92

    @pytest.mark.parametrize("query", ["country", "store", "top"])
    def test_93_days_is_rejected_everywhere(self, query):
        end = D1 + timedelta(days=92)
        calls = {
            "country": lambda s: s.country_daily("ES", D1, end),
            "store": lambda s: s.store_kpis("ES-MAD-001", D1, end),
            "top": lambda s: s.top_products("ES", D1, end, limit=10),
        }
        with pytest.raises(InvalidParams, match="92"):
            calls[query](loaded())

    def test_period_is_checked_before_the_store_lookup(self):
        with pytest.raises(InvalidParams):
            loaded().store_kpis("ES-NOPE-999", date(2026, 10, 9), D1)


class TestFreshness:
    def test_none_until_something_is_loaded(self):
        service = loaded(FakeKpiReadModel(loaded_at=None))

        assert service.freshness() is None

    def test_reports_the_loaded_marker(self):
        freshness = loaded().freshness()

        assert (freshness.last_business_date, freshness.loaded_at) == (D2, LOADED_AT)


def failed_first_load() -> tuple[FakeKpiReadModel, KpiService]:
    read_model = FakeKpiReadModel()
    read_model.error = ConnectionError("warehouse unreachable")
    service = KpiService(read_model)
    service.try_refresh()
    return read_model, service


class TestUnavailable:
    @pytest.mark.parametrize(
        "query",
        [
            lambda s: s.country_daily("ES", D1, D2),
            lambda s: s.store_kpis("ES-MAD-001", D1, D2),
            lambda s: s.top_products("ES", D1, D2, limit=5),
            lambda s: s.stores(),
            lambda s: s.freshness(),
        ],
    )
    def test_nothing_ever_loaded_is_not_the_same_as_empty(self, query):
        _, service = failed_first_load()

        with pytest.raises(ReadModelUnavailable):
            query(service)

    def test_an_empty_warehouse_is_available_and_padded(self):
        service = KpiService(FakeKpiReadModel(loaded_at=None))
        service.try_refresh()

        assert [d.has_data for d in service.country_daily("ES", D1, D2).days] == [False, False]

    def test_the_next_successful_refresh_recovers(self):
        read_model, service = failed_first_load()
        read_model.error = None

        service.try_refresh()

        assert service.country_daily("ES", D1, D1).totals.tickets == 4

    def test_a_failed_reload_keeps_serving_the_previous_snapshot(self):
        read_model = FakeKpiReadModel()
        service = KpiService(read_model)
        service.try_refresh()
        read_model.error = ConnectionError("warehouse unreachable")

        service.try_refresh()

        assert service.country_daily("ES", D1, D1).totals.tickets == 4

    def test_try_refresh_logs_the_failure(self, caplog):
        failed_first_load()

        assert "warehouse unreachable" in caplog.text


class TestUnknownStores:
    def test_aggregates_of_unknown_stores_are_reported_in_a_warning(self, caplog):
        rows = [store_day("XX-GHOST-001", D1, tickets=9)]

        KpiService(FakeKpiReadModel(store_days=rows)).refresh()

        assert "XX-GHOST-001" in caplog.text


class TestRefresh:
    def test_first_refresh_loads_and_the_same_marker_does_not_reload(self):
        read_model = FakeKpiReadModel()
        service = KpiService(read_model)

        assert service.refresh() is True
        assert service.refresh() is False
        assert read_model.snapshot_reads == 1

    def test_nothing_is_read_while_the_warehouse_is_empty(self):
        read_model = FakeKpiReadModel(loaded_at=None)

        assert KpiService(read_model).refresh() is False
        assert read_model.snapshot_reads == 0

    def test_a_new_loaded_at_swaps_in_the_new_data(self):
        read_model = FakeKpiReadModel()
        service = loaded(read_model)
        read_model.replace([store_day("ES-MAD-001", D1, tickets=7)], LOADED_AT + timedelta(hours=1))

        assert service.refresh() is True
        assert service.country_daily("ES", D1, D1).totals.tickets == 7

    def test_queries_never_touch_the_read_model(self):
        read_model = FakeKpiReadModel()
        service = loaded(read_model)
        reads = read_model.snapshot_reads

        service.country_daily("ES", D1, D2)
        service.store_kpis("ES-MAD-001", D1, D2)
        service.top_products("ES", D1, D2, limit=5)

        assert read_model.snapshot_reads == reads

    def test_poll_reloads_on_change_and_survives_a_failing_read(self):
        stop = threading.Event()

        class Flaky(FakeKpiReadModel):
            calls = 0

            def freshness(self):
                self.calls += 1
                if self.calls == 1:
                    raise ConnectionError("warehouse down")
                if self.calls == 3:
                    self.replace([store_day("ES-MAD-001", D1, tickets=7)], LOADED_AT + timedelta(hours=1))
                if self.calls == 4:
                    stop.set()
                return super().freshness()

        read_model = Flaky()
        service = KpiService(read_model)

        service.poll(stop, interval=0)

        assert service.country_daily("ES", D1, D1).totals.tickets == 7
