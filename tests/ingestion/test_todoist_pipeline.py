"""End-to-end tests of loading the Todoist raw files into a DuckLake in tmp_path."""

import datetime as dt

import dlt
import duckdb
import pytest
from requests import HTTPError
from todoist_helpers import DAY, FETCHED_AT, NEXT_DAY, responses, write_raw

from ingestion.todoist import COLUMNS, TOKEN_ENV, TodoistFormatError, load, main

DATASET = "brz_todoist"
DAY_BEFORE = dt.date(2026, 3, 9)
LATER = "20260310T220000Z"  # a second fetch, one hour after the fixture's
SNAPSHOT_TABLES = ("tasks", "projects", "sections", "labels", "productivity_stats")
DUCKDB_TYPES = {
    "text": "VARCHAR",
    "bigint": "BIGINT",
    "double": "DOUBLE",
    "bool": "BOOLEAN",
    "timestamp": "TIMESTAMP WITH TIME ZONE",
    "json": "JSON",
}


def day_before_events() -> dict[str, list]:
    """The fixture events moved one day back, with their own activity IDs."""
    pages = responses()
    for page in pages["activities"]:
        for row in page["results"]:
            row["id"] -= 1000
            row["event_date"] = move_back(row["event_date"])
    for row in pages["completed_tasks"][0]["items"]:
        row["completed_at"] = move_back(row["completed_at"])
    return {key: pages[key] for key in ("activities", "completed_tasks")}


def move_back(time: str) -> str:
    return (dt.datetime.fromisoformat(time) - dt.timedelta(days=1)).isoformat()


def write_two_days(raw_dir) -> None:
    """DAY as in the fixture, and the day before with fewer tasks."""
    write_raw(raw_dir, "events", DAY)
    write_raw(raw_dir, "snapshots", NEXT_DAY)
    write_raw(raw_dir, "events", DAY_BEFORE, "20260309T210000Z", **day_before_events())
    write_raw(raw_dir, "snapshots", DAY, "20260309T210000Z", tasks=responses()["tasks"][1:])


def query(lake_dir, sql: str) -> list[tuple]:
    """Read the lake with plain DuckDB, the way dbt-duckdb will."""
    con = duckdb.connect()
    con.execute(f"ATTACH 'ducklake:sqlite:{lake_dir / 'dozou.sqlite'}' AS dozou (READ_ONLY)")
    return con.execute(sql).fetchall()


def describe(lake_dir, table: str) -> dict[str, str]:
    rows = query(lake_dir, f"DESCRIBE dozou.{DATASET}.{table}")
    return {name: data_type for name, data_type, *_ in rows if not name.startswith("_dlt")}


def rows(lake_dir, table: str, where: str = "true") -> list[tuple]:
    columns = ", ".join(f'"{name}"' for name in sorted(describe(lake_dir, table)))
    return query(lake_dir, f"SELECT {columns} FROM dozou.{DATASET}.{table} WHERE {where} ORDER BY ALL")


def all_rows(lake_dir) -> dict[str, list[tuple]]:
    return {table: rows(lake_dir, table) for table in COLUMNS}


class TestLoad:
    @pytest.mark.criterion("todoist-ingest", "3.1")
    def test_creates_tables_with_fixed_names_and_types(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_two_days(todoist_raw_dir)

        # When
        counts = load([DAY], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert counts == {
            "activities": 3,
            "completed_tasks": 2,
            "productivity_stats": 1,
            "tasks": 3,
            "projects": 2,
            "sections": 1,
            "labels": 1,
        }
        found = query(todoist_lake_dir, "SELECT table_name FROM duckdb_tables() WHERE database_name = 'dozou'")
        assert {name for (name,) in found if not name.startswith("_dlt")} == set(COLUMNS)
        for table, columns in COLUMNS.items():
            expected = {name: DUCKDB_TYPES[data_type] for name, data_type in columns.items()}
            expected["_source_file_name"] = "VARCHAR"
            if table in SNAPSHOT_TABLES:
                expected["snapshot_date"] = "DATE"
            assert describe(todoist_lake_dir, table) == expected, table

        # Written out, to catch a mistake in COLUMNS itself.
        assert describe(todoist_lake_dir, "activities") == {
            "id": "VARCHAR",
            "extra_data_id": "VARCHAR",
            "event_date": "TIMESTAMP WITH TIME ZONE",
            "object_type": "VARCHAR",
            "object_id": "VARCHAR",
            "event_type": "VARCHAR",
            "parent_project_id": "VARCHAR",
            "parent_item_id": "VARCHAR",
            "initiator_id": "VARCHAR",
            "extra_data": "JSON",
            "_source_file_name": "VARCHAR",
        }
        assert set(describe(todoist_lake_dir, "productivity_stats")) == {
            "snapshot_date",
            "completed_count",
            "karma",
            "karma_last_update",
            "karma_trend",
            "days_items",
            "week_items",
            "karma_graph_data",
            "karma_update_reasons",
            "goals",
            "_source_file_name",
        }
        assert describe(todoist_lake_dir, "tasks")["deadline"] == "JSON"  # null in every row

    @pytest.mark.criterion("todoist-ingest", "3.2")
    def test_changes_nothing_when_a_day_is_reloaded(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_two_days(todoist_raw_dir)
        load([DAY], todoist_raw_dir, todoist_lake_dir)
        before = all_rows(todoist_lake_dir)

        # When
        load([DAY], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert all_rows(todoist_lake_dir) == before

    @pytest.mark.criterion("todoist-ingest", "3.3")
    def test_loads_only_the_requested_days(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_two_days(todoist_raw_dir)

        # When
        load([DAY], todoist_raw_dir, todoist_lake_dir)
        only_day = all_rows(todoist_lake_dir)
        load([DAY_BEFORE], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert query(
            todoist_lake_dir, f"SELECT DISTINCT id LIKE '%100_' FROM dozou.{DATASET}.activities ORDER BY 1"
        ) == [
            (False,),
            (True,),
        ]
        assert len(only_day["activities"]) == 3
        assert rows(todoist_lake_dir, "activities", "id LIKE '%100_'") == only_day["activities"]
        for table in SNAPSHOT_TABLES:
            assert rows(todoist_lake_dir, table, f"snapshot_date = '{NEXT_DAY}'") == only_day[table]
        assert len(rows(todoist_lake_dir, "tasks", f"snapshot_date = '{DAY}'")) == 1

    @pytest.mark.criterion("todoist-ingest", "3.3")
    def test_gives_the_same_rows_for_a_range_and_single_days(self, todoist_raw_dir, todoist_lake_dir, tmp_path):
        # Given
        write_two_days(todoist_raw_dir)
        load([DAY], todoist_raw_dir, todoist_lake_dir)
        load([DAY_BEFORE], todoist_raw_dir, todoist_lake_dir)

        # When
        load([DAY_BEFORE, DAY], todoist_raw_dir, tmp_path / "other")

        # Then
        assert all_rows(tmp_path / "other") == all_rows(todoist_lake_dir)

    @pytest.mark.criterion("todoist-ingest", "3.4")
    def test_replaces_the_snapshot_of_the_same_day(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_two_days(todoist_raw_dir)
        load([DAY_BEFORE, DAY], todoist_raw_dir, todoist_lake_dir)
        day_before = rows(todoist_lake_dir, "tasks", f"snapshot_date = '{DAY}'")
        tasks = responses()["tasks"][:1]  # the second page is gone
        tasks[0]["results"][0]["content"] = "書き換えたタスク"
        write_raw(todoist_raw_dir, "snapshots", NEXT_DAY, LATER, tasks=tasks)

        # When
        load([DAY], todoist_raw_dir, todoist_lake_dir)

        # Then
        contents = query(
            todoist_lake_dir,
            f"SELECT id, content FROM dozou.{DATASET}.tasks WHERE snapshot_date = '{NEXT_DAY}' ORDER BY id",
        )
        assert contents == [("taskDaily", "書き換えたタスク"), ("taskTimed", "架空のタスク taskTimed")]
        assert rows(todoist_lake_dir, "tasks", f"snapshot_date = '{DAY}'") == day_before
        assert len(rows(todoist_lake_dir, "productivity_stats", f"snapshot_date = '{NEXT_DAY}'")) == 1

    @pytest.mark.criterion("todoist-ingest", "3.5")
    def test_keeps_activities_when_a_later_file_has_none(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_two_days(todoist_raw_dir)
        completed = responses()["completed_tasks"]
        completed[0]["items"][0]["content"] = "書き換えたタスク"
        write_raw(todoist_raw_dir, "events", DAY, LATER, activities=None, completed_tasks=completed)

        # When
        counts = load([DAY], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert (counts["activities"], counts["completed_tasks"]) == (3, 2)
        found = query(todoist_lake_dir, f"SELECT content, _source_file_name FROM dozou.{DATASET}.completed_tasks")
        assert ("書き換えたタスク", f"events/2026-03-10/{LATER}.json") in found

    @pytest.mark.criterion("todoist-ingest", "3.6")
    def test_keeps_both_completions_of_a_task(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_two_days(todoist_raw_dir)  # the same two tasks are completed on both days
        load([DAY_BEFORE, DAY], todoist_raw_dir, todoist_lake_dir)
        before = rows(todoist_lake_dir, "completed_tasks")

        # When
        load([DAY_BEFORE], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert len(before) == 4
        assert rows(todoist_lake_dir, "completed_tasks") == before

    @pytest.mark.criterion("todoist-ingest", "3.7")
    def test_fails_without_loading_when_a_file_is_invalid(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_two_days(todoist_raw_dir)
        load([DAY], todoist_raw_dir, todoist_lake_dir)
        before = all_rows(todoist_lake_dir)
        write_raw(
            todoist_raw_dir, "snapshots", NEXT_DAY, LATER, labels=[{"results": [{"id": None}]}], tasks=[{"results": []}]
        )

        # When
        with pytest.raises(TodoistFormatError, match="labels: row 1: column id"):
            load([DAY_BEFORE, DAY], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert all_rows(todoist_lake_dir) == before

    @pytest.mark.criterion("todoist-ingest", "3.7")
    def test_creates_no_lake_when_the_first_load_is_invalid(self, todoist_raw_dir, tmp_path):
        # Given
        write_raw(todoist_raw_dir, "events", DAY, completed_tasks=None)

        # When
        with pytest.raises(TodoistFormatError, match="completed_tasks"):
            load([DAY], todoist_raw_dir, tmp_path / "new-lake")

        # Then
        assert not (tmp_path / "new-lake").exists()

    @pytest.mark.criterion("todoist-ingest", "3.9")
    def test_loads_the_requested_day_after_a_failed_load(self, todoist_raw_dir, todoist_lake_dir, monkeypatch):
        # Given
        write_two_days(todoist_raw_dir)
        # dlt forgets a failed package while the dataset does not exist yet.
        load([DAY_BEFORE], todoist_raw_dir, todoist_lake_dir)

        def fail(*args, **kwargs):
            raise RuntimeError("load stopped")

        with monkeypatch.context() as patch:
            patch.setattr(dlt.Pipeline, "load", fail)
            with pytest.raises(RuntimeError, match="load stopped"):
                load([DAY_BEFORE], todoist_raw_dir, todoist_lake_dir)

        # When
        load([DAY], todoist_raw_dir, todoist_lake_dir)

        # Then
        ids = query(todoist_lake_dir, f"SELECT id FROM dozou.{DATASET}.activities ORDER BY id")
        assert ids == [(f"1000000000000000{n}",) for n in ("0001", "0002", "0003", "1001", "1002", "1003")]

    def test_fills_a_new_column_when_a_day_is_reloaded(self, todoist_raw_dir, todoist_lake_dir, monkeypatch):
        # Given
        write_two_days(todoist_raw_dir)
        with monkeypatch.context() as patch:
            for table, column in (("labels", "order"), ("projects", "public_access")):
                patch.delitem(COLUMNS[table], column)
            load([DAY], todoist_raw_dir, todoist_lake_dir)

        # When
        load([DAY], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert query(todoist_lake_dir, f'SELECT "order" FROM dozou.{DATASET}.labels') == [(1,)]
        assert query(todoist_lake_dir, f"SELECT public_access FROM dozou.{DATASET}.projects") == [(False,), (False,)]

    def test_accepts_a_day_without_events(self, todoist_raw_dir, todoist_lake_dir):
        # Given
        write_raw(todoist_raw_dir, "events", DAY)
        write_raw(todoist_raw_dir, "events", DAY_BEFORE, activities=[{"results": []}], completed_tasks=[{"items": []}])
        load([DAY], todoist_raw_dir, todoist_lake_dir)
        before = rows(todoist_lake_dir, "activities")

        # When
        counts = load([DAY_BEFORE], todoist_raw_dir, todoist_lake_dir)

        # Then
        assert rows(todoist_lake_dir, "activities") == before
        assert counts["tasks"] is None  # never had a row


@pytest.mark.usefixtures("todoist_main_env")
class TestMain:
    @pytest.mark.criterion("todoist-ingest", "4")
    def test_does_not_load_when_the_fetch_fails(self, todoist_lake_dir, todoist_api):
        # Given
        todoist_api.fail("labels", 400)

        # When
        with pytest.raises(HTTPError, match="400"):
            main([])

        # Then
        assert not (todoist_lake_dir / "dozou.sqlite").exists()

    def test_fetches_and_loads_yesterday(self, todoist_lake_dir, todoist_raw_dir, todoist_api, capsys):
        # When
        code = main([])

        # Then
        assert code == 0
        assert (todoist_raw_dir / "events" / "2026-03-10" / f"{FETCHED_AT}.json").exists()
        assert len(rows(todoist_lake_dir, "activities")) == 3
        assert "brz_todoist.activities: 3 rows" in capsys.readouterr().out

    def test_loads_without_a_token(self, todoist_lake_dir, todoist_raw_dir, todoist_api, monkeypatch, capsys):
        # Given
        monkeypatch.delenv(TOKEN_ENV)
        write_raw(todoist_raw_dir, "events", DAY)

        # When
        code = main(["load", "--date", "2026-03-10"])

        # Then
        assert code == 0
        assert todoist_api.requests == []
        out = capsys.readouterr().out
        assert "brz_todoist.completed_tasks: 2 rows" in out
        assert "brz_todoist.tasks: no table yet" in out
