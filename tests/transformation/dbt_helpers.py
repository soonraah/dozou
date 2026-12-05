"""Constants and helpers shared by the dbt tests and their conftest."""

import shutil
from pathlib import Path

import duckdb

from ingestion.money_forward import run
from tests.ingestion.money_forward_helpers import FIXTURES

PROJECT_DIR = Path(__file__).resolve().parents[2] / "transformation"


def connect_lake(lake_dir: Path) -> duckdb.DuckDBPyConnection:
    """Plain DuckDB, without dbt, attached to the lake in lake_dir as `dozou`."""
    con = duckdb.connect()
    con.execute(f"ATTACH 'ducklake:sqlite:{lake_dir / 'dozou.sqlite'}' AS dozou (READ_ONLY)")
    return con


def load_bronze(lake_dir: Path, work_dir: Path) -> None:
    """Load the fictional MoneyForward fixtures into the bronze layer of the lake in lake_dir.

    The silver models read bronze through source(), so a lake without it cannot be built.
    The inbox and dlt's pipeline state go under work_dir, never the shared ~/.dlt/.
    """
    inbox = work_dir / "inbox"
    shutil.copytree(FIXTURES, inbox)
    run(inbox.as_uri(), lake_dir, work_dir / "pipelines")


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
