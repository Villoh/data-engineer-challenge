from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from retail.infrastructure.snowflake.kpi_reader import SnowflakeKpiReadModel
from retail.ports.reading import Freshness, ModelDayAgg, StoreDayAgg
from tests.infrastructure.snowflake.fake_snowflake import FakeDatabase, ObjectDoesNotExist

D = Decimal
FINISHED = datetime(2026, 10, 5, 6, 0, tzinfo=UTC)

STORE_DAY_ROW = ("ES-MAD-001", date(2026, 10, 1), 3, 5, D("100.00"), D("100.00"), 1, D("10.00"), D("10.00"))
MODEL_DAY_ROW = ("ES", "M1", "Camisa", "CAMISAS", date(2026, 10, 1), 5, D("100.00"))


def read_model(**tables) -> tuple[SnowflakeKpiReadModel, FakeDatabase]:
    db = FakeDatabase({name.upper(): rows for name, rows in tables.items()})
    return SnowflakeKpiReadModel(db.connect), db


class TestFreshness:
    def test_is_the_newest_successful_run_in_one_cheap_query(self):
        model, db = read_model(pipeline_runs=[(date(2026, 10, 4), FINISHED)])

        assert model.freshness() == Freshness(date(2026, 10, 4), FINISHED)
        (sql,) = db.executed
        assert "FROM PIPELINE_RUNS" in sql
        assert "STATUS = 'SUCCESS'" in sql
        assert sql.endswith("ORDER BY FINISHED_AT DESC LIMIT 1")

    def test_none_without_a_successful_run(self):
        model, _ = read_model(pipeline_runs=[])

        assert model.freshness() is None


class TestTables:
    def test_store_days_load_the_whole_table(self):
        model, db = read_model(agg_store_day=[STORE_DAY_ROW])

        assert model.store_days() == [
            StoreDayAgg(
                "ES-MAD-001", date(2026, 10, 1), 3, 5, D("100.00"), D("100.00"), 1, D("10.00"), D("10.00")
            )
        ]
        assert "FROM AGG_STORE_DAY" in db.executed[0]
        assert "WHERE" not in db.executed[0]

    def test_model_days_load_the_whole_table(self):
        model, db = read_model(agg_model_country_day=[MODEL_DAY_ROW])

        assert model.model_days() == [
            ModelDayAgg("ES", "M1", "Camisa", "CAMISAS", date(2026, 10, 1), 5, D("100.00"))
        ]
        assert "FROM AGG_MODEL_COUNTRY_DAY" in db.executed[0]
        assert "WHERE" not in db.executed[0]

    def test_numbers_never_go_through_float(self):
        # a driver configured to return floats or strings must not leak binary artefacts
        row = ("ES-MAD-001", date(2026, 10, 1), D("3"), "5", 10.1, "20.10", D("1"), 0.3, D("0.30"))
        model, _ = read_model(agg_store_day=[row])

        (agg,) = model.store_days()

        assert (agg.tickets, agg.sales_units, agg.returns_units) == (3, 5, 1)
        assert (agg.sales_net_local, agg.sales_net_eur) == (D("10.1"), D("20.10"))
        assert agg.returns_net_local == D("0.3")
        assert isinstance(agg.tickets, int)


class TestConnections:
    def test_errors_propagate_and_the_connection_is_still_closed(self):
        model, db = read_model()  # no tables: deploy has not run

        with pytest.raises(ObjectDoesNotExist):
            model.freshness()

        assert db.closed == db.opened == 1
