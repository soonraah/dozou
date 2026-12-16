"""Building the productivity gold models in transformation/ from the fixture Todoist bronze in tmp_path."""

import pytest
from dbt_helpers import columns, connect_lake, table_type

from tests.transformation.load_fixture_bronze import load_fixture_bronze

SOURCES = ("todoist",)
SELECT = ("--select", "silver.todoist", "gold.productivity")

# Table -> columns in order, with their types.
GOLD_COLUMNS = {
    "fct_task_completions": [
        ("activity_id", "VARCHAR"),
        ("occurred_at", "TIMESTAMP WITH TIME ZONE"),
        ("occurred_date", "DATE"),
        ("task_key", "VARCHAR"),
        ("project_key", "VARCHAR"),
        ("is_recurring", "BOOLEAN"),
        ("is_overdue_at_completion", "BOOLEAN"),
        ("labels", "VARCHAR[]"),
        ("priority", "BIGINT"),
        ("priority_label", "VARCHAR"),
    ],
    "fct_open_task_snapshots": [
        ("snapshot_date", "DATE"),
        ("task_key", "VARCHAR"),
        ("project_key", "VARCHAR"),
        ("due_date", "DATE"),
        ("is_overdue", "BOOLEAN"),
        ("num_postponements", "BIGINT"),
        ("labels", "VARCHAR[]"),
        ("priority", "BIGINT"),
        ("priority_label", "VARCHAR"),
    ],
    "dim_task": [
        ("task_key", "VARCHAR"),
        ("task_id", "VARCHAR"),
        ("content", "VARCHAR"),
        ("due_string", "VARCHAR"),
        ("added_at", "TIMESTAMP WITH TIME ZONE"),
        ("parent_task_key", "VARCHAR"),
        ("section_name", "VARCHAR"),
    ],
    "dim_project": [("project_key", "VARCHAR"), ("project_id", "VARCHAR"), ("name", "VARCHAR")],
}

PRIMARY_KEYS = {
    "fct_task_completions": "activity_id",
    "fct_open_task_snapshots": "snapshot_date || '|' || task_key",
    "dim_task": "task_key",
    "dim_project": "project_key",
}


def gold_rows(con) -> dict[str, list[tuple]]:
    """Every row of each gld_productivity table, in a stable order."""
    return {
        table: con.sql(f"SELECT * FROM dozou.gld_productivity.{table} ORDER BY ALL").fetchall()
        for table in GOLD_COLUMNS
    }


class TestProductivityGold:
    @pytest.mark.criterion("productivity-gold", "2.1")
    def test_writes_the_four_models_as_tables(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        result = dbt_env.dbt("build", *SELECT)

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            assert {table: table_type(con, "gld_productivity", table) for table in GOLD_COLUMNS} == dict.fromkeys(
                GOLD_COLUMNS, "BASE TABLE"
            )
            assert {table: columns(con, "gld_productivity", table) for table in GOLD_COLUMNS} == GOLD_COLUMNS

    @pytest.mark.criterion("productivity-gold", "2.2")
    def test_keeps_every_completion_of_silver(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        result = dbt_env.dbt("build", *SELECT)

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            gold = con.sql("SELECT activity_id FROM dozou.gld_productivity.fct_task_completions ORDER BY 1").fetchall()
            silver = con.sql(
                "SELECT activity_id FROM dozou.slv_todoist.activities "
                "WHERE object_type = 'item' AND event_type = 'completed' ORDER BY 1"
            ).fetchall()
        assert gold == silver
        assert len(gold) == 2

    @pytest.mark.criterion("productivity-gold", "2.3")
    def test_keeps_every_open_task_of_silver(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        result = dbt_env.dbt("build", *SELECT)

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            (gold,) = con.sql("SELECT count(*) FROM dozou.gld_productivity.fct_open_task_snapshots").fetchone()
            (silver,) = con.sql("SELECT count(*) FROM dozou.slv_todoist.tasks").fetchone()
        assert gold == silver
        assert gold > 0

    @pytest.mark.criterion("productivity-gold", "2.4")
    def test_joins_every_fact_row_to_the_dimensions(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        result = dbt_env.dbt("build", *SELECT)

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            completed_once = con.sql(
                "SELECT content FROM dozou.gld_productivity.dim_task WHERE task_key = md5('taskOnce')"
            ).fetchall()
            joined = {
                fact: con.sql(
                    f"SELECT count(*) FROM dozou.gld_productivity.{fact} "
                    "JOIN dozou.gld_productivity.dim_task USING (task_key) "
                    "JOIN dozou.gld_productivity.dim_project USING (project_key)"
                ).fetchone()[0]
                for fact in ("fct_task_completions", "fct_open_task_snapshots")
            }
            totals = {
                fact: con.sql(f"SELECT count(*) FROM dozou.gld_productivity.{fact}").fetchone()[0]
                for fact in ("fct_task_completions", "fct_open_task_snapshots")
            }
        assert completed_once == [("架空のタスク taskOnce",)]
        assert joined == totals

    @pytest.mark.criterion("productivity-gold", "2.5")
    def test_changes_nothing_when_built_twice(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)
        dbt_env.dbt("build", *SELECT)
        with connect_lake(dbt_env.lake_dir) as con:
            before = gold_rows(con)

        # When
        result = dbt_env.dbt("build", *SELECT)

        # Then
        assert result.success
        assert all(before.values())
        with connect_lake(dbt_env.lake_dir) as con:
            assert gold_rows(con) == before

    @pytest.mark.criterion("productivity-gold", "2.6")
    def test_runs_the_key_and_relationship_tests(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        result = dbt_env.dbt("build", *SELECT)

        # Then
        tests = [
            r
            for r in result.result.results
            if r.node.resource_type == "test" and r.node.attached_node.startswith("model.dozou.productivity__")
        ]
        found = {
            (
                r.node.test_metadata.name,
                r.node.attached_node.removeprefix("model.dozou.productivity__"),
                r.node.test_metadata.kwargs["column_name"],
            )
            for r in tests
        }
        not_null = {("dim_task", "task_key"), ("dim_project", "project_key"), ("fct_task_completions", "activity_id")}
        not_null |= {("fct_open_task_snapshots", "snapshot_date"), ("fct_open_task_snapshots", "task_key")}
        assert found >= {("unique", table, key) for table, key in PRIMARY_KEYS.items()} | {
            ("not_null", table, key) for table, key in not_null
        } | {
            ("relationships", fact, key)
            for fact in ("fct_task_completions", "fct_open_task_snapshots")
            for key in ("task_key", "project_key")
        }
        assert all(r.status == "pass" for r in tests)
