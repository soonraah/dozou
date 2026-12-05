"""Building the finance silver models in transformation/ from the fixture bronze in tmp_path."""

import pytest
from dbt_helpers import columns, connect_lake, load_bronze

TRANSACTION_COLUMNS = [
    ("transaction_id", "VARCHAR"),
    ("transaction_date", "DATE"),
    ("description", "VARCHAR"),
    ("amount_jpy", "BIGINT"),
    ("financial_institution", "VARCHAR"),
    ("major_category", "VARCHAR"),
    ("minor_category", "VARCHAR"),
    ("memo", "VARCHAR"),
    ("is_transfer", "BOOLEAN"),
    ("is_calculation_target", "BOOLEAN"),
]


def table_type(con, schema: str, table: str) -> str | None:
    row = con.sql(
        "SELECT table_type FROM information_schema.tables WHERE table_catalog = 'dozou' "
        f"AND table_schema = '{schema}' AND table_name = '{table}'"
    ).fetchone()
    return row[0] if row else None


class TestFinanceSilver:
    @pytest.mark.criterion("mf-silver", "2.1")
    def test_writes_transactions_as_a_view_with_the_renamed_columns(self, dbt_env, tmp_path):
        # Given
        load_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert table_type(con, "slv_finance", "transactions") == "VIEW"
            assert columns(con, "slv_finance", "transactions") == TRANSACTION_COLUMNS

    @pytest.mark.criterion("mf-silver", "2.2")
    def test_keeps_every_bronze_transaction_with_its_values(self, dbt_env, tmp_path):
        # Given
        load_bronze(dbt_env.lake_dir, tmp_path)

        # When
        dbt_env.dbt("build")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            silver = con.sql(
                f"SELECT {', '.join(name for name, _ in TRANSACTION_COLUMNS)} "
                "FROM dozou.slv_finance.transactions ORDER BY 1"
            ).fetchall()
            bronze = con.sql(
                "SELECT id, date, description, amount_yen, financial_institution, major_category, minor_category, "
                "memo, is_transfer, is_calculation_target FROM dozou.brz_money_forward.transactions ORDER BY 1"
            ).fetchall()
        assert silver == bronze
        assert len(silver) == 7
        assert any(row[3] < 0 for row in silver)
