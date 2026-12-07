"""Constants and helpers shared by the dbt tests and their conftest."""

from pathlib import Path

import duckdb

PROJECT_DIR = Path(__file__).resolve().parents[2] / "transformation"


def connect_lake(lake_dir: Path) -> duckdb.DuckDBPyConnection:
    """Plain DuckDB, without dbt, attached to the lake in lake_dir as `dozou`."""
    con = duckdb.connect()
    con.execute(f"ATTACH 'ducklake:sqlite:{lake_dir / 'dozou.sqlite'}' AS dozou (READ_ONLY)")
    return con


def columns(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> list[tuple[str, str]]:
    """(column name, data type) of a table or view in the lake, in column order."""
    return con.sql(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_catalog = 'dozou' "
        f"AND table_schema = '{schema}' AND table_name = '{table}' ORDER BY ordinal_position"
    ).fetchall()


def bronze_rows(con: duckdb.DuckDBPyConnection) -> dict[str, list[tuple]]:
    """Business columns of the bronze tables, without the _dlt_ columns dlt adds."""
    rows = {}
    for table, key in [("transactions", "id"), ("asset_snapshots", "date")]:
        names = [name for name, _ in columns(con, "brz_money_forward", table) if not name.startswith("_dlt_")]
        rows[table] = con.sql(
            f"SELECT {', '.join(names)} FROM dozou.brz_money_forward.{table} ORDER BY {key}"
        ).fetchall()
    return rows


def table_type(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> str | None:
    """information_schema's table_type (BASE TABLE, VIEW) of a table in the lake, or None if it is missing."""
    row = con.sql(
        "SELECT table_type FROM information_schema.tables WHERE table_catalog = 'dozou' "
        f"AND table_schema = '{schema}' AND table_name = '{table}'"
    ).fetchone()
    return row[0] if row else None


def gold_rows(con: duckdb.DuckDBPyConnection) -> dict[str, list[tuple]]:
    """Every row of each gld_finance table, in a stable order."""
    return {
        table: con.sql(f"SELECT * FROM dozou.gld_finance.{table} ORDER BY ALL").fetchall()
        for table in ["dim_category", "fct_transactions", "fct_asset_snapshots"]
    }
