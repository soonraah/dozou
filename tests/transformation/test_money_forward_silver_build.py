"""Building the MoneyForward silver models in transformation/ from the fixture bronze in tmp_path."""

import datetime as dt

import pytest
from dbt_helpers import bronze_rows, columns, connect_lake

from tests.transformation.load_fixture_bronze import load_fixture_bronze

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

ASSET_SNAPSHOT_COLUMNS = [
    ("snapshot_date", "DATE"),
    ("total_jpy", "BIGINT"),
    ("cash_and_deposits_jpy", "BIGINT"),
    ("stocks_jpy", "BIGINT"),
    ("investment_trusts_jpy", "BIGINT"),
    ("bonds_jpy", "BIGINT"),
    ("crypto_jpy", "BIGINT"),
    ("pension_jpy", "BIGINT"),
    ("points_jpy", "BIGINT"),
    ("is_latest_in_month", "BOOLEAN"),
]

SILVER_VIEWS = {"transactions": "transaction_id", "asset_snapshots": "snapshot_date"}


def table_type(con, schema: str, table: str) -> str | None:
    row = con.sql(
        "SELECT table_type FROM information_schema.tables WHERE table_catalog = 'dozou' "
        f"AND table_schema = '{schema}' AND table_name = '{table}'"
    ).fetchone()
    return row[0] if row else None


def silver_rows(con) -> dict[str, list[tuple]]:
    return {
        view: con.sql(f"SELECT * FROM dozou.slv_money_forward.{view} ORDER BY {key}").fetchall()
        for view, key in SILVER_VIEWS.items()
    }


class TestMoneyForwardSilver:
    @pytest.mark.criterion("mf-silver", "2.1")
    @pytest.mark.criterion("silver-by-source", "2")
    def test_writes_transactions_as_a_view_with_the_renamed_columns(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert table_type(con, "slv_money_forward", "transactions") == "VIEW"
            assert columns(con, "slv_money_forward", "transactions") == TRANSACTION_COLUMNS

    @pytest.mark.criterion("mf-silver", "2.1")
    @pytest.mark.criterion("silver-by-source", "2")
    def test_writes_asset_snapshots_as_a_view_with_the_renamed_columns(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert table_type(con, "slv_money_forward", "asset_snapshots") == "VIEW"
            assert columns(con, "slv_money_forward", "asset_snapshots") == ASSET_SNAPSHOT_COLUMNS

    @pytest.mark.criterion("mf-silver", "2.2")
    @pytest.mark.criterion("silver-by-source", "2")
    def test_keeps_every_bronze_transaction_with_its_values(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        dbt_env.dbt("build")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            silver = con.sql(
                f"SELECT {', '.join(name for name, _ in TRANSACTION_COLUMNS)} "
                "FROM dozou.slv_money_forward.transactions ORDER BY 1"
            ).fetchall()
            bronze = con.sql(
                "SELECT id, date, description, amount_yen, financial_institution, major_category, minor_category, "
                "memo, is_transfer, is_calculation_target FROM dozou.brz_money_forward.transactions ORDER BY 1"
            ).fetchall()
        assert silver == bronze
        assert len(silver) == 7
        assert any(row[3] < 0 for row in silver)

    @pytest.mark.criterion("mf-silver", "2.2")
    @pytest.mark.criterion("silver-by-source", "2")
    def test_keeps_every_bronze_asset_snapshot_with_its_values(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        dbt_env.dbt("build")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            silver = con.sql(
                f"SELECT {', '.join(name for name, _ in ASSET_SNAPSHOT_COLUMNS[:-1])} "
                "FROM dozou.slv_money_forward.asset_snapshots ORDER BY 1"
            ).fetchall()
            bronze = con.sql(
                "SELECT date, total_yen, cash_and_deposits_yen, stocks_yen, investment_trusts_yen, bonds_yen, "
                "crypto_yen, pension_yen, points_yen FROM dozou.brz_money_forward.asset_snapshots ORDER BY 1"
            ).fetchall()
        assert silver == bronze
        assert len(silver) == 6

    @pytest.mark.criterion("mf-silver", "2.3")
    def test_marks_only_the_latest_snapshot_of_each_month(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        dbt_env.dbt("build")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            latest = con.sql(
                "SELECT snapshot_date FROM dozou.slv_money_forward.asset_snapshots WHERE is_latest_in_month ORDER BY 1"
            ).fetchall()
        assert latest == [
            (dt.date(2025, 12, 31),),
            (dt.date(2026, 1, 31),),
            (dt.date(2026, 2, 28),),
            (dt.date(2026, 3, 3),),
        ]

    @pytest.mark.criterion("mf-silver", "2.4")
    def test_changes_nothing_when_built_twice(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)
        dbt_env.dbt("build")
        with connect_lake(dbt_env.lake_dir) as con:
            silver_before = silver_rows(con)
            bronze_before = bronze_rows(con)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        assert all(silver_before.values())
        with connect_lake(dbt_env.lake_dir) as con:
            assert silver_rows(con) == silver_before
            assert bronze_rows(con) == bronze_before

    @pytest.mark.criterion("mf-silver", "2.5")
    def test_runs_the_primary_key_tests(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path)

        # When
        result = dbt_env.dbt("build")

        # Then
        key_tests = [
            r
            for r in result.result.results
            if r.node.resource_type == "test" and r.node.attached_node.startswith("model.dozou.money_forward__")
        ]
        assert sorted(r.node.name for r in key_tests) == [
            "not_null_money_forward__asset_snapshots_snapshot_date",
            "not_null_money_forward__transactions_transaction_id",
            "unique_money_forward__asset_snapshots_snapshot_date",
            "unique_money_forward__transactions_transaction_id",
        ]
        assert all(r.status == "pass" for r in key_tests)
