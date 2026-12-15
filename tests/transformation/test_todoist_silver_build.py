"""Building the Todoist silver models in transformation/ from the fixture bronze in tmp_path."""

import datetime as dt

import duckdb
import pytest
from dbt_helpers import columns, connect_lake, table_type

from ingestion import todoist
from ingestion.todoist import COLUMNS as BRONZE_COLUMNS
from tests.ingestion.todoist_helpers import DAY, responses, write_raw
from tests.transformation.load_fixture_bronze import load_fixture_bronze

SOURCES = ("todoist",)

TASK_COLUMNS = {
    "VARCHAR": "task_id user_id project_id section_id parent_id content description due_timezone due_string due_lang"
    " deadline_lang duration_unit added_by_uid assigned_by_uid responsible_uid completed_by_uid order_key",
    "VARCHAR[]": "labels",
    "BIGINT": "priority duration_amount num_completions num_postponements num_notes child_order day_order",
    "BOOLEAN": "is_recurring is_completed is_deleted is_collapsed",
    "TIMESTAMP WITH TIME ZONE": "due_at added_at updated_at completed_at",
    "TIMESTAMP": "due_local_datetime",
}
# View -> data type -> column names.
SILVER_COLUMNS = {
    "activities": {
        "VARCHAR": "activity_id object_type object_id event_type parent_project_id parent_item_id initiator_id name"
        " last_name content last_content description last_description completed_due_local_raw completed_date_source"
        " deadline_raw last_deadline_raw duration_unit last_duration_unit source_project_id destination_project_id"
        " section_id last_section_id responsible_uid last_responsible_uid added_by_uid added_raw client extra_data_id",
        "VARCHAR[]": "labels last_labels",
        "BIGINT": "priority last_priority duration_amount last_duration_amount num_notes child_order",
        "BOOLEAN": "is_recurring is_overdue_at_completion has_time",
        "TIMESTAMP WITH TIME ZONE": "occurred_at due_at last_due_at completed_due_at",
        "DATE": "occurred_date due_date last_due_date completed_due_date",
        "JSON": "extra_data",
    },
    "completed_tasks": TASK_COLUMNS | {"DATE": "due_date deadline_date completed_date"},
    "tasks": TASK_COLUMNS | {"DATE": "snapshot_date due_date deadline_date"},
    "projects": {
        "DATE": "snapshot_date",
        "VARCHAR": "project_id name description color icon parent_id creator_uid role view_style access_visibility"
        " order_key default_order_key",
        "JSON": "access_configuration",
        "BOOLEAN": "is_archived is_deleted is_favorite is_frozen is_shared is_collapsed is_inbox is_public"
        " can_assign_tasks can_comment",
        "TIMESTAMP WITH TIME ZONE": "created_at updated_at",
        "BIGINT": "child_order default_order",
    },
    "sections": {
        "DATE": "snapshot_date",
        "VARCHAR": "section_id project_id user_id name description order_key",
        "BOOLEAN": "is_archived is_deleted is_collapsed",
        "TIMESTAMP WITH TIME ZONE": "added_at updated_at archived_at",
        "BIGINT": "section_order",
    },
    "labels": {
        "DATE": "snapshot_date",
        "VARCHAR": "label_id name color order_key",
        "BOOLEAN": "is_favorite",
        "BIGINT": "label_order",
    },
    "productivity_stats": {
        "DATE": "snapshot_date current_daily_streak_start_date current_daily_streak_end_date"
        " current_weekly_streak_start_date current_weekly_streak_end_date last_daily_streak_start_date"
        " last_daily_streak_end_date last_weekly_streak_start_date last_weekly_streak_end_date"
        " max_daily_streak_start_date max_daily_streak_end_date max_weekly_streak_start_date"
        " max_weekly_streak_end_date",
        "BIGINT": "num_completed_tasks daily_goal weekly_goal current_daily_streak_count current_weekly_streak_count"
        " last_daily_streak_count last_weekly_streak_count max_daily_streak_count max_weekly_streak_count",
        "BIGINT[]": "ignore_days",
        "DOUBLE": "karma karma_last_update",
        "VARCHAR": "karma_trend user_id",
        "BOOLEAN": "is_vacation_mode is_karma_disabled",
    },
    "productivity_daily_completions": {
        "DATE": "snapshot_date completed_date",
        "BIGINT": "num_completed_tasks",
        "BOOLEAN": "is_latest_snapshot",
    },
    "productivity_daily_project_completions": {
        "DATE": "snapshot_date completed_date",
        "VARCHAR": "project_id",
        "BIGINT": "num_completed_tasks",
        "BOOLEAN": "is_latest_snapshot",
    },
    "productivity_weekly_completions": {
        "DATE": "snapshot_date week_start_date week_end_date",
        "BIGINT": "num_completed_tasks",
        "BOOLEAN": "is_latest_snapshot",
    },
    "productivity_weekly_project_completions": {
        "DATE": "snapshot_date week_start_date week_end_date",
        "VARCHAR": "project_id",
        "BIGINT": "num_completed_tasks",
        "BOOLEAN": "is_latest_snapshot",
    },
    "productivity_karma_days": {
        "DATE": "snapshot_date karma_date",
        "BIGINT": "avg_karma",
        "BOOLEAN": "is_latest_snapshot",
    },
    "productivity_karma_updates": {
        "DATE": "snapshot_date",
        "BIGINT": "update_no",
        "TIMESTAMP WITH TIME ZONE": "updated_at",
        "DOUBLE": "new_karma positive_karma negative_karma",
        "BIGINT[]": "positive_karma_reasons negative_karma_reasons",
    },
}
# View -> the columns of its primary key.
PRIMARY_KEYS = {
    "activities": ["activity_id"],
    "completed_tasks": ["task_id", "completed_at"],
    "tasks": ["snapshot_date", "task_id"],
    "projects": ["snapshot_date", "project_id"],
    "sections": ["snapshot_date", "section_id"],
    "labels": ["snapshot_date", "label_id"],
    "productivity_stats": ["snapshot_date"],
    "productivity_daily_completions": ["snapshot_date", "completed_date"],
    "productivity_daily_project_completions": ["snapshot_date", "completed_date", "project_id"],
    "productivity_weekly_completions": ["snapshot_date", "week_start_date"],
    "productivity_weekly_project_completions": ["snapshot_date", "week_start_date", "project_id"],
    "productivity_karma_days": ["snapshot_date", "karma_date"],
    "productivity_karma_updates": ["snapshot_date", "update_no"],
}


def silver_rows(con) -> dict[str, list[tuple]]:
    return {
        view: con.sql(f"SELECT * FROM dozou.slv_todoist.{view} ORDER BY {', '.join(key)}").fetchall()
        for view, key in PRIMARY_KEYS.items()
    }


def silver_dates(con) -> dict[str, list[tuple]]:
    """Every DATE column of every view."""
    return {
        view: con.sql(
            f"SELECT {', '.join(types['DATE'].split())} FROM dozou.slv_todoist.{view} "
            f"ORDER BY {', '.join(PRIMARY_KEYS[view])}"
        ).fetchall()
        for view, types in SILVER_COLUMNS.items()
    }


class TestTodoistSilver:
    @pytest.mark.criterion("todoist-silver", "2.1")
    def test_writes_every_model_as_a_view_with_the_specified_columns(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        result = dbt_env.dbt("build", "--select", "silver.todoist")

        # Then
        assert result.success
        with connect_lake(dbt_env.lake_dir) as con:
            for view, types in SILVER_COLUMNS.items():
                expected = [(name, data_type) for data_type, names in types.items() for name in names.split()]
                assert table_type(con, "slv_todoist", view) == "VIEW"
                assert sorted(columns(con, "slv_todoist", view)) == sorted(expected)

    @pytest.mark.criterion("todoist-silver", "2.2")
    def test_keeps_every_bronze_row(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        dbt_env.dbt("build", "--select", "silver.todoist")

        # Then
        with connect_lake(dbt_env.lake_dir) as con:
            silver, bronze = (
                {t: con.sql(f"SELECT count(*) FROM dozou.{schema}.{t}").fetchone()[0] for t in BRONZE_COLUMNS}
                for schema in ["slv_todoist", "brz_todoist"]
            )
        assert silver == bronze
        assert all(silver.values())

    @pytest.mark.criterion("todoist-silver", "2.3")
    def test_returns_the_same_dates_in_every_session_time_zone(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)
        dbt_env.dbt("build", "--select", "silver.todoist")

        # When
        dates = {}
        with connect_lake(dbt_env.lake_dir) as con:
            for time_zone in ["UTC", "Asia/Tokyo"]:
                con.execute(f"SET TimeZone = '{time_zone}'")
                dates[time_zone] = silver_dates(con)

        # Then
        assert dates["UTC"] == dates["Asia/Tokyo"]
        # Completed at 2026-03-09 15:30 UTC, which is the next day in Japan.
        assert dates["UTC"]["completed_tasks"][1][-1] == dt.date(2026, 3, 10)

    @pytest.mark.criterion("todoist-silver", "2.4")
    def test_changes_nothing_when_built_twice(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)
        dbt_env.dbt("build", "--select", "silver.todoist")
        with connect_lake(dbt_env.lake_dir) as con:
            before = silver_rows(con)

        # When
        result = dbt_env.dbt("build", "--select", "silver.todoist")

        # Then
        assert result.success
        assert all(before.values())
        with connect_lake(dbt_env.lake_dir) as con:
            assert silver_rows(con) == before

    @pytest.mark.criterion("todoist-silver", "2.5")
    def test_runs_the_primary_key_tests(self, dbt_env, tmp_path):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)

        # When
        result = dbt_env.dbt("build", "--select", "silver.todoist")

        # Then
        key_tests = [r for r in result.result.results if r.node.resource_type == "test"]
        assert all(r.status == "pass" for r in key_tests)
        checks = {
            (
                r.node.attached_node.removeprefix("model.dozou.todoist__"),
                r.node.test_metadata.name,
                r.node.test_metadata.kwargs["column_name"],
            )
            for r in key_tests
        }
        assert checks == {(view, "unique", " || '|' || ".join(key)) for view, key in PRIMARY_KEYS.items()} | {
            (view, "not_null", column) for view, key in PRIMARY_KEYS.items() for column in key
        }

    @pytest.mark.parametrize("time_zone", ["UTC", "Asia/Tokyo"])
    def test_fails_to_read_an_activity_due_without_a_time_zone(self, dbt_env, tmp_path, time_zone):
        # Given
        load_fixture_bronze(dbt_env.lake_dir, tmp_path, SOURCES)
        dbt_env.dbt("build", "--select", "silver.todoist")
        pages = responses()["activities"]
        pages[0]["results"][0]["extra_data"]["due_date"] = "2026-03-10T23:30:00.000000"
        raw_dir = tmp_path / "zoneless"
        write_raw(raw_dir, "events", DAY, activities=pages)
        todoist.load([DAY], raw_dir, dbt_env.lake_dir)

        # When / Then
        with connect_lake(dbt_env.lake_dir) as con:
            con.execute(f"SET TimeZone = '{time_zone}'")
            with pytest.raises(duckdb.InvalidInputException, match="Could not parse string"):
                con.sql("SELECT due_date FROM dozou.slv_todoist.activities").fetchall()
