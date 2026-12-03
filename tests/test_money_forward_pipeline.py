"""End-to-end tests of the MoneyForward pipeline against a DuckLake in tmp_path.

Numbers in the test names refer to the completion criteria in
docs/superpowers/specs/2026-12-02-mf-csv-ingest-design.md.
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

JAN = "収入・支出詳細_2026-01-01_2026-01-31.csv"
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


def rewrite(path, old: str, new: str) -> None:
    text = path.read_bytes().decode("cp932")
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode("cp932"))


def drop_line(path, needle: str) -> None:
    lines = path.read_bytes().decode("cp932").splitlines(keepends=True)
    kept = [line for line in lines if needle not in line]
    assert len(kept) == len(lines) - 1
    path.write_bytes("".join(kept).encode("cp932"))


def test_2_1_loads_rows_with_fixed_names_and_types(lake_env):
    load(lake_env)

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


def test_lake_files_stay_in_lake_dir(lake_env):
    load(lake_env)

    assert (lake_env.lake_dir / "dozou.sqlite").is_file()
    # DuckLake inlines inserts of up to 10 rows into the catalog, so the tiny
    # fixtures write no Parquet files. The table folders still show the data path.
    data = lake_env.lake_dir / "dozou.files" / "brz_money_forward"
    assert (data / "transactions").is_dir()
    assert (data / "asset_snapshots").is_dir()
    assert os.listdir(".") == []  # nothing written to the working directory


def test_2_2_reloading_the_same_files_changes_nothing(lake_env):
    load(lake_env)
    before = (
        rows(lake_env, "transactions", "id"),
        rows(lake_env, "asset_snapshots", "date"),
    )

    load(lake_env)

    after = (
        rows(lake_env, "transactions", "id"),
        rows(lake_env, "asset_snapshots", "date"),
    )
    assert after == before


def test_2_3_reloading_a_month_propagates_deletes_and_updates(lake_env):
    load(lake_env)
    feb_before = [r for r in rows(lake_env, "transactions", "id") if "Feb" in r[9]]

    jan = lake_env.inbox / JAN
    drop_line(jan, "fixtureJan0000000000000000000000000000000004")
    rewrite(jan, '"-1200"', '"-1500"')
    load(lake_env)

    tx = {r[9]: r for r in rows(lake_env, "transactions", "id")}
    assert "fixtureJan0000000000000000000000000000000004" not in tx
    assert tx["fixtureJan0000000000000000000000000000000001"][3] == -1500
    assert [r for r in tx.values() if "Feb" in r[9]] == feb_before
    assert len(tx) == 6


def test_2_4_asset_snapshots_keep_daily_rows_and_take_new_values(lake_env):
    load(lake_env)

    assets = lake_env.inbox / ASSET_FILE_NAME
    drop_line(assets, '"2026/03/02"')
    drop_line(assets, '"2026/03/03"')
    rewrite(
        assets, '"2025/12/31","1000000","450000"', '"2025/12/31","1001000","451000"'
    )
    load(lake_env)

    snapshots = {r[0]: r for r in rows(lake_env, "asset_snapshots", "date")}
    assert len(snapshots) == 6  # daily rows dropped by MoneyForward stay in bronze
    assert dt.date(2026, 3, 3) in snapshots
    assert snapshots[dt.date(2025, 12, 31)][1:3] == (1001000, 451000)


def assert_run_fails_and_lake_is_unchanged(env, match: str) -> None:
    before = (rows(env, "transactions", "id"), rows(env, "asset_snapshots", "date"))
    with pytest.raises(MoneyForwardFormatError, match=match):
        load(env)
    after = (rows(env, "transactions", "id"), rows(env, "asset_snapshots", "date"))
    assert after == before


def test_2_5_unexpected_header_fails_without_loading(lake_env):
    load(lake_env)
    # Change a value that would otherwise be loaded, so a partial load would show.
    rewrite(lake_env.inbox / JAN, '"-1200"', '"-9999"')
    rewrite(lake_env.inbox / ASSET_FILE_NAME, '"暗号資産（円）",', "")

    assert_run_fails_and_lake_is_unchanged(lake_env, "header")


def test_2_5_extra_column_fails_without_loading(lake_env):
    load(lake_env)
    path = lake_env.inbox / ASSET_FILE_NAME
    lines = path.read_bytes().decode("cp932").splitlines()
    path.write_bytes(
        ("\n".join(line + ',"0"' for line in lines) + "\n").encode("cp932")
    )

    assert_run_fails_and_lake_is_unchanged(lake_env, "header")


def test_2_6_date_outside_the_month_fails_without_loading(lake_env):
    load(lake_env)
    rewrite(lake_env.inbox / JAN, '"2026/01/28"', '"2026/02/01"')

    assert_run_fails_and_lake_is_unchanged(lake_env, "period")


def test_2_7_partial_month_file_fails_without_loading(lake_env):
    load(lake_env)
    jan = lake_env.inbox / JAN
    jan.rename(lake_env.inbox / "収入・支出詳細_2026-01-01_2026-01-15.csv")

    assert_run_fails_and_lake_is_unchanged(lake_env, "1 か月")


def test_2_7_same_month_twice_fails_without_loading(lake_env):
    load(lake_env)
    # Only one file per name fits in a folder, so a second copy of a month arrives
    # as the browser's "(1)" name. The parse tests cover two files with one name.
    second = lake_env.inbox / "収入・支出詳細_2026-01-01_2026-01-31 (1).csv"
    second.write_bytes((lake_env.inbox / JAN).read_bytes())

    assert_run_fails_and_lake_is_unchanged(lake_env, "unknown")


def test_missing_directory_fails_without_creating_the_lake(lake_env):
    missing = lake_env.inbox.parent / "no-such-dir"
    with pytest.raises(MoneyForwardFormatError, match="no CSV files"):
        run(missing.as_uri(), lake_env.lake_dir, pipelines_dir=lake_env.pipelines_dir)
    assert not lake_env.lake_dir.exists()


def test_counts_report_a_table_without_rows_as_missing(lake_env):
    for path in lake_env.inbox.iterdir():
        if path.name != ASSET_FILE_NAME:
            path.unlink()

    counts = table_counts(load(lake_env))

    assert counts == {"transactions": None, "asset_snapshots": 6}


def test_dlt_telemetry_is_off_in_the_tests(lake_env):
    assert dlt.config.get("runtime.dlthub_telemetry", bool) is False


def test_3_plain_duckdb_can_attach_the_lake(lake_env):
    load(lake_env)

    con = connect(lake_env)
    got = con.execute(f"SELECT count(*) FROM dozou.{DATASET}.transactions").fetchone()
    assert got == (7,)


def test_2_3_deletes_propagate_when_rows_are_stored_as_parquet(lake_env):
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
    load(lake_env)

    ids = {r[9] for r in rows(lake_env, "transactions", "id")}
    assert f"fixtureMar{25:032d}" not in ids
    assert len(ids) == 7 + 24
