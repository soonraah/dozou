"""Building the finance gold models in transformation/ from the fixture bronze in tmp_path."""

import datetime as dt

import pytest
from dbt_helpers import columns, connect_lake, table_type

from tests.ingestion.money_forward_helpers import JAN, rewrite
from tests.transformation.load_fixture_bronze import load_fixture_bronze

DIM_CATEGORY_COLUMNS = [("category_key", "VARCHAR"), ("major_category", "VARCHAR"), ("minor_category", "VARCHAR")]

FCT_TRANSACTION_COLUMNS = [
    ("transaction_id", "VARCHAR"),
    ("transaction_date", "DATE"),
    ("transaction_month", "DATE"),
    ("category_key", "VARCHAR"),
    ("description", "VARCHAR"),
    ("amount_jpy", "BIGINT"),
    ("financial_institution", "VARCHAR"),
    ("memo", "VARCHAR"),
]

FCT_ASSET_SNAPSHOT_COLUMNS = [
    ("snapshot_month", "DATE"),
    ("asset_type", "VARCHAR"),
    ("snapshot_date", "DATE"),
    ("amount_jpy", "BIGINT"),
]

ASSET_TYPES = {"cash_and_deposits", "stocks", "investment_trusts", "bonds", "crypto", "pension", "points"}

FIXTURE_CATEGORIES = {
    ("食費", "食料品"),
    ("収入", "給与"),
    ("未分類", "未分類"),
    ("食費", "カフェ"),
    ("教養・教育", "書籍"),
    ("水道・光熱費", "電気代"),
}


def reload_bronze(lake_dir, work_dir) -> None:
    """Load the inbox that load_fixture_bronze left in work_dir again, after a test changed it."""
    from ingestion.money_forward import run

    run((work_dir / "inbox").as_uri(), lake_dir, work_dir / "pipelines")


class TestFinanceGold:
    @pytest.mark.criterion("finance-gold", "2.1")
    def test_writes_dim_category_as_a_table(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert table_type(con, "gld_finance", "dim_category") == "BASE TABLE"
            assert columns(con, "gld_finance", "dim_category") == DIM_CATEGORY_COLUMNS

    @pytest.mark.criterion("finance-gold", "2.2")
    def test_lists_each_category_of_silver_once(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        dbt_env.dbt("build")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            rows = con.sql(
                "SELECT category_key, major_category, minor_category FROM dozou.gld_finance.dim_category"
            ).fetchall()
        assert {(major, minor) for _, major, minor in rows} == FIXTURE_CATEGORIES
        assert len(rows) == len(FIXTURE_CATEGORIES)
        assert all(key is not None for key, _, _ in rows)
        assert len({key for key, _, _ in rows}) == len(rows)

    def test_keys_categories_with_a_null_part(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)
        rewrite(tmp_path / "inbox" / JAN, '"食料品"', '""')
        reload_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            rows = con.sql("SELECT category_key, minor_category FROM dozou.gld_finance.dim_category").fetchall()
        assert (None in {minor for _, minor in rows}) is True
        assert all(key is not None for key, _ in rows)
        assert len({key for key, _ in rows}) == len(rows)

    @pytest.mark.criterion("finance-gold", "2.1")
    def test_writes_fct_transactions_as_a_table(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert table_type(con, "gld_finance", "fct_transactions") == "BASE TABLE"
            assert columns(con, "gld_finance", "fct_transactions") == FCT_TRANSACTION_COLUMNS

    @pytest.mark.criterion("finance-gold", "2.2")
    def test_keeps_the_calculated_non_transfer_transactions(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        dbt_env.dbt("build")

        # Then
        shared = "transaction_id, transaction_date, description, amount_jpy, financial_institution, memo"
        with connect_lake(dbt_env.lake_dir) as con:
            gold = con.sql(f"SELECT {shared} FROM dozou.gld_finance.fct_transactions ORDER BY 1").fetchall()
            silver = con.sql(
                f"SELECT {shared} FROM dozou.slv_money_forward.transactions "
                "WHERE NOT is_transfer AND is_calculation_target ORDER BY 1"
            ).fetchall()
            (wrong_months,) = con.sql(
                "SELECT count(*) FROM dozou.gld_finance.fct_transactions "
                "WHERE transaction_month <> date_trunc('month', transaction_date)"
            ).fetchone()
            (joined,) = con.sql(
                "SELECT count(*) FROM dozou.gld_finance.fct_transactions "
                "INNER JOIN dozou.gld_finance.dim_category USING (category_key)"
            ).fetchone()
        assert gold == silver
        assert len(gold) == 5
        assert wrong_months == 0
        assert joined == 5

    @pytest.mark.criterion("finance-gold", "2.1")
    def test_writes_fct_asset_snapshots_as_a_table(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert table_type(con, "gld_finance", "fct_asset_snapshots") == "BASE TABLE"
            assert columns(con, "gld_finance", "fct_asset_snapshots") == FCT_ASSET_SNAPSHOT_COLUMNS

    @pytest.mark.criterion("finance-gold", "2.3")
    def test_keeps_the_latest_snapshot_of_each_month_by_asset_type(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        dbt_env.dbt("build")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            gold = con.sql(
                "SELECT snapshot_month, asset_type, snapshot_date, amount_jpy "
                "FROM dozou.gld_finance.fct_asset_snapshots ORDER BY ALL"
            ).fetchall()
            silver = con.sql(
                "SELECT date_trunc('month', snapshot_date)::date, replace(asset_type, '_jpy', ''), "
                "snapshot_date, amount "
                "FROM (UNPIVOT (SELECT * EXCLUDE (total_jpy, is_latest_in_month) "
                "FROM dozou.slv_money_forward.asset_snapshots WHERE is_latest_in_month) "
                "ON COLUMNS(* EXCLUDE (snapshot_date)) INTO NAME asset_type VALUE amount) ORDER BY ALL"
            ).fetchall()
        assert gold == silver
        assert len(gold) == 28
        assert {(month, asset_type) for month, asset_type, _, _ in gold} == {
            (month, asset_type)
            for month in [dt.date(2025, 12, 1), dt.date(2026, 1, 1), dt.date(2026, 2, 1), dt.date(2026, 3, 1)]
            for asset_type in ASSET_TYPES
        }
        assert {snapshot_date for _, _, snapshot_date, _ in gold} == {
            dt.date(2025, 12, 31),
            dt.date(2026, 1, 31),
            dt.date(2026, 2, 28),
            dt.date(2026, 3, 3),
        }
        assert (dt.date(2026, 3, 1), "cash_and_deposits", dt.date(2026, 3, 3), 500000) in gold
