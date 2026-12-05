"""Running the dbt project in transformation/ against a DuckLake in tmp_path."""

import dataclasses
import shutil
from pathlib import Path

import duckdb
import pytest
from dbt.adapters.duckdb.connections import DuckDBConnectionManager
from dbt_helpers import PROJECT_DIR

from ingestion.money_forward import run
from tests.ingestion.money_forward_helpers import FIXTURES

SAMPLE_TABLES = {"examples": "dozou.slv_sample.examples", "fct_examples": "dozou.gld_sample.fct_examples"}


def connect_lake(lake_dir: Path) -> duckdb.DuckDBPyConnection:
    """Plain DuckDB, without dbt, attached to the lake in lake_dir as `dozou`."""
    con = duckdb.connect()
    con.execute(f"ATTACH 'ducklake:sqlite:{lake_dir / 'dozou.sqlite'}' AS dozou (READ_ONLY)")
    return con


def sample_rows(con: duckdb.DuckDBPyConnection) -> dict[str, list[tuple]]:
    return {
        name: con.sql(f"SELECT * FROM {table} ORDER BY example_id").fetchall() for name, table in SAMPLE_TABLES.items()
    }


def bronze_rows(con: duckdb.DuckDBPyConnection) -> dict[str, list[tuple]]:
    """Business columns of the bronze tables, without the _dlt_ columns dlt adds."""
    rows = {}
    for table, key in [("transactions", "id"), ("asset_snapshots", "date")]:
        columns = [
            c
            for (c,) in con.sql(
                "SELECT column_name FROM information_schema.columns WHERE table_catalog = 'dozou' "
                f"AND table_schema = 'brz_money_forward' AND table_name = '{table}' AND column_name NOT LIKE '_dlt_%' "
                "ORDER BY ordinal_position"
            ).fetchall()
        ]
        rows[table] = con.sql(
            f"SELECT {', '.join(columns)} FROM dozou.brz_money_forward.{table} ORDER BY {key}"
        ).fetchall()
    return rows


class TestDbtProject:
    @pytest.mark.criterion("dbt-project", "2.1")
    def test_passes_debug(self, dbt_env):
        # When
        result = dbt_env.dbt("debug")

        # Then
        assert result.success

    @pytest.mark.criterion("dbt-project", "2.2")
    def test_writes_the_sample_models_with_the_naming_rules(self, dbt_env):
        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        nodes = result.result.results
        assert {r.node.resource_type for r in nodes} == {"model", "test", "unit_test"}
        assert all(r.status in ("success", "pass") for r in nodes)
        with connect_lake(dbt_env.lake_dir) as con:
            schemas = [
                name
                for (name,) in con.sql(
                    "SELECT schema_name FROM duckdb_schemas() WHERE database_name = 'dozou' ORDER BY ALL"
                ).fetchall()
            ]
            tables = con.sql(
                "SELECT table_schema, table_name, table_type FROM information_schema.tables "
                "WHERE table_catalog = 'dozou' ORDER BY ALL"
            ).fetchall()
            rows = sample_rows(con)
        assert schemas == ["gld_sample", "main", "slv_sample"]
        assert tables == [
            ("gld_sample", "fct_examples", "BASE TABLE"),
            ("slv_sample", "examples", "VIEW"),
        ]
        assert rows["fct_examples"] == rows["examples"]
        assert len(rows["examples"]) == 100
        assert rows["examples"][0] == (1, "example 1")

    @pytest.mark.criterion("dbt-project", "2.3")
    def test_writes_the_gold_table_as_parquet_files(self, dbt_env):
        # When
        dbt_env.dbt("build")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            files = [
                Path(f)
                for (f,) in con.sql(
                    "SELECT data_file FROM ducklake_list_files('dozou', 'fct_examples', schema => 'gld_sample')"
                ).fetchall()
            ]
        assert files
        assert all(f.suffix == ".parquet" and f.is_relative_to(dbt_env.lake_dir / "dozou.files") for f in files)
        assert all(f.exists() for f in files)

    @pytest.mark.criterion("dbt-project", "2.4")
    def test_changes_nothing_when_built_twice(self, dbt_env):
        # Given
        dbt_env.dbt("build")
        with connect_lake(dbt_env.lake_dir) as con:
            before = sample_rows(con)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert sample_rows(con) == before

    @pytest.mark.criterion("dbt-project", "2.5")
    def test_leaves_bronze_unchanged_when_the_lake_holds_dlt_tables(self, dbt_env, tmp_path):
        # Given
        inbox = tmp_path / "inbox"
        shutil.copytree(FIXTURES, inbox)
        run(inbox.as_uri(), dbt_env.lake_dir, tmp_path / "pipelines")
        with connect_lake(dbt_env.lake_dir) as con:
            before = bronze_rows(con)

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        assert all(before.values())
        with connect_lake(dbt_env.lake_dir) as con:
            assert bronze_rows(con) == before
            assert len(sample_rows(con)["fct_examples"]) == 100

    @pytest.mark.criterion("dbt-project", "2.6")
    @pytest.mark.parametrize(
        ("model_path", "sql"),
        [
            # outside any layer directory
            ("models/sample__stray.sql", "select 1 as stray_id"),
            # a layer dbt does not write
            ("models/bronze/sample/sample__stray.sql", "select 1 as stray_id"),
            # no <domain>__ prefix
            ("models/silver/sample/stray.sql", "select 1 as stray_id"),
            # the prefix names another domain
            ("models/silver/sample/other__stray.sql", "select 1 as stray_id"),
            # sets its own schema
            ("models/silver/sample/sample__stray.sql", "{{ config(schema='elsewhere') }} select 1 as stray_id"),
            # sets its own table name
            ("models/silver/sample/sample__stray.sql", "{{ config(alias='elsewhere') }} select 1 as stray_id"),
        ],
    )
    def test_fails_when_a_model_breaks_the_naming_rules(self, dbt_env, tmp_path, model_path, sql):
        # Given
        project = tmp_path / "project"
        shutil.copytree(PROJECT_DIR, project, ignore=shutil.ignore_patterns("target", "logs"))
        (project / model_path).parent.mkdir(parents=True, exist_ok=True)
        (project / model_path).write_text(sql + "\n")
        env = dataclasses.replace(dbt_env, project_dir=project)

        # When
        result = env.dbt("build")

        # Then
        assert not result.success
        assert "dozou naming rule:" in str(result.exception)
        assert model_path in str(result.exception)
        assert list(dbt_env.lake_dir.iterdir()) == []

    def test_fails_when_the_lake_dir_is_missing(self, dbt_env, monkeypatch):
        # Given
        missing = dbt_env.lake_dir / "missing"
        monkeypatch.setenv("DOZOU_LAKE_DIR", str(missing))

        # When
        result = dbt_env.dbt("debug")

        # Then
        assert not result.success
        assert not missing.exists()

    def test_writes_nothing_under_the_project_dir(self, dbt_env):
        # Given
        before = sorted(PROJECT_DIR.rglob("*"))

        # When
        dbt_env.dbt("build")

        # Then
        assert sorted(PROJECT_DIR.rglob("*")) == before

    def test_releases_the_lake_after_each_call(self, dbt_env):
        # When
        dbt_env.dbt("build")

        # Then
        # A real `dbt build` is a new process; keeping DuckDB open between calls would
        # skip reopening the catalog and share state between tests.
        assert DuckDBConnectionManager._ENV is None

    def test_writes_to_the_lake_named_by_the_env_on_each_call(self, dbt_env, monkeypatch, tmp_path):
        # Given
        dbt_env.dbt("build")
        other = tmp_path / "other_lake"
        other.mkdir()
        monkeypatch.setenv("DOZOU_LAKE_DIR", str(other))

        # When
        result = dbt_env.dbt("build")

        # Then
        assert result.success
        with connect_lake(other) as con:
            assert len(sample_rows(con)["fct_examples"]) == 100
