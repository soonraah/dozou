"""Building the finance gold models in transformation/ from the fixture bronze in tmp_path."""

import pytest
from dbt_helpers import columns, connect_lake, table_type

from tests.ingestion.money_forward_helpers import JAN, rewrite
from tests.transformation.load_fixture_bronze import load_fixture_bronze

DIM_CATEGORY_COLUMNS = [("category_key", "VARCHAR"), ("major_category", "VARCHAR"), ("minor_category", "VARCHAR")]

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
