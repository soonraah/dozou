"""End-to-end tests of the MoneyForward pipeline against a DuckLake in tmp_path.

Tests marked with criterion verify a completion criterion of the feature's spec.
feature_list.json gives the spec of each feature.
"""

import datetime as dt
import os

import dlt
import duckdb
import pytest

from ingestion.money_forward import (
    ASSET_FILE_NAME,
    MoneyForwardFormatError,
    run,
    table_counts,
)
from money_forward_helpers import JAN, drop_line, rewrite

DATASET = "brz_money_forward"


def load(env):
    return run(env.bucket_url, env.lake_dir, pipelines_dir=env.pipelines_dir)


def connect(env) -> duckdb.DuckDBPyConnection:
    """Open the lake with plain DuckDB, the way dbt-duckdb will."""
    con = duckdb.connect()
    catalog = env.lake_dir / "dozou.sqlite"
    con.execute(f"ATTACH 'ducklake:sqlite:{catalog}' AS dozou")
    return con


def rows(env, table: str, order_by: str) -> list[tuple]:
    con = connect(env)
    cols = [
        r[0]
        for r in con.execute(f"DESCRIBE dozou.{DATASET}.{table}").fetchall()
        if not r[0].startswith("_dlt")
    ]
    return con.execute(
        f"SELECT {', '.join(cols)} FROM dozou.{DATASET}.{table} ORDER BY {order_by}"
    ).fetchall()


def count(env, table: str) -> int:
    return (
        connect(env)
        .execute(f"SELECT count(*) FROM dozou.{DATASET}.{table}")
        .fetchone()[0]
    )


def assert_run_fails_and_lake_is_unchanged(env, match: str) -> None:
    before = (rows(env, "transactions", "id"), rows(env, "asset_snapshots", "date"))
    with pytest.raises(MoneyForwardFormatError, match=match):
        load(env)
    after = (rows(env, "transactions", "id"), rows(env, "asset_snapshots", "date"))
    assert after == before


class TestRun:
    @pytest.mark.criterion("mf-csv-ingest", "2.1")
    def test_loads_rows_with_fixed_names_and_types(self, lake_env):
        # When
        load(lake_env)

        # Then
        assert count(lake_env, "transactions") == 7
        assert count(lake_env, "asset_snapshots") == 6

        con = connect(lake_env)
        types = {
            table: {
                name: dtype
                for name, dtype, *_ in con.execute(
                    f"DESCRIBE dozou.{DATASET}.{table}"
                ).fetchall()
                if not name.startswith("_dlt")
            }
            for table in ("transactions", "asset_snapshots")
        }
        assert types["transactions"] == {
            "is_calculation_target": "BOOLEAN",
            "date": "DATE",
            "description": "VARCHAR",
            "amount_yen": "BIGINT",
            "financial_institution": "VARCHAR",
            "major_category": "VARCHAR",
            "minor_category": "VARCHAR",
            "memo": "VARCHAR",  # every value is empty in the fixtures
            "is_transfer": "BOOLEAN",
            "id": "VARCHAR",
            "source_month": "DATE",
            "_source_file_name": "VARCHAR",
        }
        assert types["asset_snapshots"] == {
            "date": "DATE",
            "total_yen": "BIGINT",
            "cash_and_deposits_yen": "BIGINT",
            "stocks_yen": "BIGINT",
            "investment_trusts_yen": "BIGINT",
            "bonds_yen": "BIGINT",
            "crypto_yen": "BIGINT",
            "pension_yen": "BIGINT",
            "points_yen": "BIGINT",
            "_source_file_name": "VARCHAR",
        }

    @pytest.mark.criterion("mf-csv-ingest", "2.2")
    def test_changes_nothing_when_the_same_files_are_reloaded(self, lake_env):
        # Given
        load(lake_env)
        before = (
            rows(lake_env, "transactions", "id"),
            rows(lake_env, "asset_snapshots", "date"),
        )

        # When
        load(lake_env)

        # Then
        after = (
            rows(lake_env, "transactions", "id"),
            rows(lake_env, "asset_snapshots", "date"),
        )
        assert after == before

    @pytest.mark.criterion("mf-csv-ingest", "2.3")
    def test_propagates_deletes_and_updates_when_a_month_is_reloaded(self, lake_env):
        # Given
        load(lake_env)
        feb_before = [r for r in rows(lake_env, "transactions", "id") if "Feb" in r[9]]

        jan = lake_env.inbox / JAN
        drop_line(jan, "fixtureJan0000000000000000000000000000000004")
        rewrite(jan, '"-1200"', '"-1500"')

        # When
        load(lake_env)

        # Then
        tx = {r[9]: r for r in rows(lake_env, "transactions", "id")}
        assert "fixtureJan0000000000000000000000000000000004" not in tx
        assert tx["fixtureJan0000000000000000000000000000000001"][3] == -1500
        assert [r for r in tx.values() if "Feb" in r[9]] == feb_before
        assert len(tx) == 6

    @pytest.mark.criterion("mf-csv-ingest", "2.3")
    def test_propagates_deletes_when_rows_are_stored_as_parquet(self, lake_env):
        # Given
        # More than DuckLake's 10-row inlining limit, so the rows go to Parquet files
        # like a real month does.
        header = (lake_env.inbox / JAN).read_bytes().decode("cp932").splitlines()[0]
        lines = [header] + [
            f'"1","2026/03/{day:02d}","架空店{day}","-{day}00","テスト銀行",'
            f'"食費","食料品","","0","fixtureMar{day:032d}"'
            for day in range(1, 26)
        ]
        march = lake_env.inbox / "収入・支出詳細_2026-03-01_2026-03-31.csv"
        march.write_bytes(("\n".join(lines) + "\n").encode("cp932"))
        load(lake_env)
        assert any((lake_env.lake_dir / "dozou.files").rglob("*.parquet"))

        drop_line(march, f"fixtureMar{25:032d}")

        # When
        load(lake_env)

        # Then
        ids = {r[9] for r in rows(lake_env, "transactions", "id")}
        assert f"fixtureMar{25:032d}" not in ids
        assert len(ids) == 7 + 24

    @pytest.mark.criterion("mf-csv-ingest", "2.4")
    def test_keeps_daily_rows_and_takes_new_values_when_reloaded(self, lake_env):
        # Given
        load(lake_env)

        assets = lake_env.inbox / ASSET_FILE_NAME
        drop_line(assets, '"2026/03/02"')
        drop_line(assets, '"2026/03/03"')
        rewrite(
            assets, '"2025/12/31","1000000","450000"', '"2025/12/31","1001000","451000"'
        )

        # When
        load(lake_env)

        # Then
        snapshots = {r[0]: r for r in rows(lake_env, "asset_snapshots", "date")}
        assert len(snapshots) == 6  # daily rows dropped by MoneyForward stay in bronze
        assert dt.date(2026, 3, 3) in snapshots
        assert snapshots[dt.date(2025, 12, 31)][1:3] == (1001000, 451000)

    @pytest.mark.criterion("mf-csv-ingest", "2.5")
    def test_fails_without_loading_when_a_header_column_is_missing(self, lake_env):
        # Given
        load(lake_env)
        # Change a value that would otherwise be loaded, so a partial load would show.
        rewrite(lake_env.inbox / JAN, '"-1200"', '"-9999"')
        rewrite(lake_env.inbox / ASSET_FILE_NAME, '"暗号資産（円）",', "")

        # When / Then
        assert_run_fails_and_lake_is_unchanged(lake_env, "header")

    @pytest.mark.criterion("mf-csv-ingest", "2.5")
    def test_fails_without_loading_when_there_is_an_extra_column(self, lake_env):
        # Given
        load(lake_env)
        path = lake_env.inbox / ASSET_FILE_NAME
        lines = path.read_bytes().decode("cp932").splitlines()
        path.write_bytes(
            ("\n".join(line + ',"0"' for line in lines) + "\n").encode("cp932")
        )

        # When / Then
        assert_run_fails_and_lake_is_unchanged(lake_env, "header")

    @pytest.mark.criterion("mf-csv-ingest", "2.6")
    def test_fails_without_loading_when_a_date_is_outside_the_month(self, lake_env):
        # Given
        load(lake_env)
        rewrite(lake_env.inbox / JAN, '"2026/01/28"', '"2026/02/01"')

        # When / Then
        assert_run_fails_and_lake_is_unchanged(lake_env, "period")

    @pytest.mark.criterion("mf-csv-ingest", "2.7")
    def test_fails_without_loading_when_a_file_covers_part_of_a_month(self, lake_env):
        # Given
        load(lake_env)
        jan = lake_env.inbox / JAN
        jan.rename(lake_env.inbox / "収入・支出詳細_2026-01-01_2026-01-15.csv")

        # When / Then
        assert_run_fails_and_lake_is_unchanged(lake_env, "1 か月")

    @pytest.mark.criterion("mf-csv-ingest", "2.7")
    def test_fails_without_loading_when_a_month_comes_twice(self, lake_env):
        # Given
        load(lake_env)
        # Only one file per name fits in a folder, so a second copy of a month arrives
        # as the browser's "(1)" name. The parse tests cover two files with one name.
        second = lake_env.inbox / "収入・支出詳細_2026-01-01_2026-01-31 (1).csv"
        second.write_bytes((lake_env.inbox / JAN).read_bytes())

        # When / Then
        assert_run_fails_and_lake_is_unchanged(lake_env, "unknown")

    @pytest.mark.criterion("mf-csv-ingest", "3")
    def test_lets_plain_duckdb_attach_the_lake(self, lake_env):
        # Given
        load(lake_env)

        # When
        con = connect(lake_env)
        got = con.execute(
            f"SELECT count(*) FROM dozou.{DATASET}.transactions"
        ).fetchone()

        # Then
        assert got == (7,)

    def test_writes_lake_files_only_under_the_lake_dir(self, lake_env):
        # When
        load(lake_env)

        # Then
        assert (lake_env.lake_dir / "dozou.sqlite").is_file()
        # DuckLake inlines inserts of up to 10 rows into the catalog, so the tiny
        # fixtures write no Parquet files. The table folders still show the data path.
        data = lake_env.lake_dir / "dozou.files" / "brz_money_forward"
        assert (data / "transactions").is_dir()
        assert (data / "asset_snapshots").is_dir()
        assert os.listdir(".") == []  # nothing written to the working directory

    def test_fails_without_creating_the_lake_when_the_inbox_is_missing(self, lake_env):
        # Given
        missing = lake_env.inbox.parent / "no-such-dir"

        # When / Then
        with pytest.raises(MoneyForwardFormatError, match="no CSV files"):
            run(
                missing.as_uri(),
                lake_env.lake_dir,
                pipelines_dir=lake_env.pipelines_dir,
            )
        assert not lake_env.lake_dir.exists()


class TestTableCounts:
    def test_reports_the_count_as_missing_when_a_table_has_no_rows(self, lake_env):
        # Given
        for path in lake_env.inbox.iterdir():
            if path.name != ASSET_FILE_NAME:
                path.unlink()

        # When
        counts = table_counts(load(lake_env))

        # Then
        assert counts == {"transactions": None, "asset_snapshots": 6}


class TestNoDltTelemetry:
    def test_turns_dlt_telemetry_off(self, lake_env):
        # When / Then
        assert dlt.config.get("runtime.dlthub_telemetry", bool) is False
