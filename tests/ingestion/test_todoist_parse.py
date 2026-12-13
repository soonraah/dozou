"""Tests of validating the Todoist raw files and converting them to rows."""

import datetime as dt
import traceback

import pytest
from todoist_helpers import DAY, FETCHED_AT, NEXT_DAY, responses, write_raw

from ingestion.todoist import TodoistFormatError, read_tables


def write_day(raw_dir, **overrides) -> None:
    """Both raw files of DAY; each override goes to the file that has its key."""
    events = {key: value for key, value in overrides.items() if key in ("activities", "completed_tasks")}
    snapshot = {key: value for key, value in overrides.items() if key not in events}
    write_raw(raw_dir, "events", DAY, **events)
    write_raw(raw_dir, "snapshots", NEXT_DAY, **snapshot)


def changed(key: str, **values) -> dict[str, list]:
    """The fixture pages of one raw key with values set on its first row."""
    pages = responses()[key]
    rows = pages[0]["items" if key == "completed_tasks" else "results"]
    rows[0].update(values)
    return {key: pages}


class TestReadTables:
    @pytest.mark.criterion("todoist-ingest", "3.7")
    @pytest.mark.parametrize(
        ("overrides", "match"),
        [
            # a null key
            (changed("activities", id=None), "activities: row 1: column id"),
            # a null completion time, which is part of the key
            (changed("completed_tasks", completed_at=None), "completed_tasks: row 1: column completed_at"),
            # a null event time
            (changed("activities", event_date=None), "column event_date"),
            # a number sent as text
            (changed("tasks", priority="1"), "tasks: row 1: column priority"),
            # a boolean where a number belongs
            (changed("tasks", priority=True), "column priority"),
            # a number too large for a bigint column
            (changed("tasks", day_order=2**63), "tasks: row 1: column day_order"),
            # a boolean sent as text
            (changed("tasks", checked="true"), "column checked"),
            # a time without a timezone
            (changed("tasks", added_at="2026-03-10T09:00:00"), "column added_at"),
            # text where an object belongs
            (changed("tasks", due="2026-03-10"), "column due"),
            # a page without its rows
            ({"tasks": [{"next_cursor": None}]}, "tasks: page 1"),
            # no pages at all
            ({"tasks": None}, "tasks"),
            # a row that is not an object
            ({"labels": [{"results": ["home"]}]}, "labels: row 1"),
        ],
    )
    def test_rejects_malformed_responses(self, tmp_path, overrides, match):
        # Given
        write_day(tmp_path, **overrides)

        # When / Then
        with pytest.raises(TodoistFormatError, match=match):
            read_tables(tmp_path, [DAY])

    @pytest.mark.criterion("todoist-ingest", "3.7")
    @pytest.mark.parametrize(
        ("edit", "match"),
        [
            # cut off in the middle
            (lambda text: text[:100], "not JSON"),
            # one raw key is missing
            (lambda text: text.replace('"labels": [{"results"', '"other": [{"results"', 1), "labels"),
            # moved to the directory of another day
            (lambda text: text.replace('"date": "2026-03-11"', '"date": "2026-03-12"', 1), "date"),
            # JSON, but not an object
            (lambda text: "[]", "date"),
        ],
    )
    def test_rejects_malformed_files(self, tmp_path, edit, match):
        # Given
        write_day(tmp_path)
        path = tmp_path / "snapshots" / str(NEXT_DAY) / f"{FETCHED_AT}.json"
        before = path.read_text(encoding="utf-8")
        path.write_text(edit(before), encoding="utf-8")
        assert path.read_text(encoding="utf-8") != before

        # When / Then
        with pytest.raises(TodoistFormatError, match=match):
            read_tables(tmp_path, [DAY])

    @pytest.mark.criterion("todoist-ingest", "3.7")
    @pytest.mark.parametrize(
        ("overrides", "match"),
        [
            # midnight belongs to the next day
            (changed("activities", event_date="2026-03-10T15:00:00Z"), "column event_date"),
            # one second before the day starts in Tokyo
            (changed("completed_tasks", completed_at="2026-03-09T14:59:59Z"), "column completed_at"),
        ],
    )
    def test_rejects_events_outside_the_day(self, tmp_path, overrides, match):
        # Given
        write_day(tmp_path, **overrides)

        # When / Then
        with pytest.raises(TodoistFormatError, match=match):
            read_tables(tmp_path, [DAY])

    @pytest.mark.criterion("todoist-ingest", "3.7")
    @pytest.mark.parametrize(
        "broken", [{"added_at": "secret-value"}, {"due": "secret-value"}, {"priority": "secret-value"}]
    )
    def test_hides_values_in_errors(self, tmp_path, broken):
        # Given
        write_day(tmp_path, **changed("tasks", **broken))

        # When
        with pytest.raises(TodoistFormatError, match="tasks: row 1") as error:
            read_tables(tmp_path, [DAY])

        # Then
        text = "".join(traceback.format_exception(error.value))
        assert "secret-value" not in text
        assert "架空のタスク" not in text

    @pytest.mark.criterion("todoist-ingest", "3.8")
    def test_warns_about_unknown_keys_once(self, tmp_path, capsys):
        # Given
        pages = responses()["tasks"]
        for page in pages:
            for row in page["results"]:
                row["new_key"] = "secret-value"
        write_day(tmp_path, tasks=pages)

        # When
        tables = read_tables(tmp_path, [DAY])

        # Then
        assert "new_key" not in tables["tasks"][0]
        err = capsys.readouterr().err
        assert err.count("new_key") == 1
        assert "tasks" in err
        assert "secret-value" not in err

    @pytest.mark.criterion("todoist-ingest", "3.10")
    def test_fails_when_events_are_missing(self, tmp_path):
        # Given
        write_raw(tmp_path, "snapshots", NEXT_DAY)

        # When / Then
        with pytest.raises(TodoistFormatError, match="2026-03-10"):
            read_tables(tmp_path, [DAY])

    def test_converts_the_fixture_rows(self, tmp_path):
        # Given
        write_day(tmp_path)

        # When
        tables = read_tables(tmp_path, [DAY])

        # Then
        assert {table: len(rows) for table, rows in tables.items()} == {
            "activities": 3,
            "completed_tasks": 2,
            "tasks": 3,
            "projects": 2,
            "sections": 1,
            "labels": 1,
            "productivity_stats": 1,
        }
        activity = next(row for row in tables["activities"] if row["id"] == "10000000000000001001")
        assert activity["event_date"] == dt.datetime(2026, 3, 9, 15, 30, tzinfo=dt.UTC)
        assert activity["_source_file_name"] == f"events/2026-03-10/{FETCHED_AT}.json"
        task = next(row for row in tables["tasks"] if row["id"] == "taskZone")
        assert task["snapshot_date"] == NEXT_DAY
        assert task["due"]["timezone"] == "Europe/Madrid"
        assert {row["id"]: row["is_archived"] for row in tables["projects"]} == {"projInbox": False, "projOld": True}

    def test_keeps_the_archived_project_when_listed_twice(self, tmp_path):
        # Given
        write_day(tmp_path, **changed("projects_archived", id="projInbox"))

        # When
        projects = read_tables(tmp_path, [DAY])["projects"]

        # Then
        assert [(row["id"], row["is_archived"]) for row in projects] == [("projInbox", True)]

    @pytest.mark.parametrize(
        ("key", "table", "column", "value", "expected"),
        [
            # an ID sent as a number
            ("activities", "activities", "object_id", 123, "123"),
            # an offset other than Z
            ("tasks", "tasks", "added_at", "2026-03-10T09:00:00+09:00", dt.datetime(2026, 3, 10, tzinfo=dt.UTC)),
            # the API tells an empty text from null
            ("tasks", "tasks", "description", "", ""),
        ],
    )
    def test_accepts_equivalent_values(self, tmp_path, key, table, column, value, expected):
        # Given
        write_day(tmp_path, **changed(key, **{column: value}))

        # When
        rows = read_tables(tmp_path, [DAY])[table]

        # Then
        assert rows[0][column] == expected

    def test_fills_a_missing_key_with_null(self, tmp_path):
        # Given
        pages = responses()["tasks"]
        del pages[0]["results"][0]["section_id"]
        write_day(tmp_path, tasks=pages)

        # When
        rows = read_tables(tmp_path, [DAY])["tasks"]

        # Then
        assert rows[0]["section_id"] is None

    def test_reports_days_without_a_snapshot(self, tmp_path, capsys):
        # Given
        write_raw(tmp_path, "events", DAY)

        # When
        tables = read_tables(tmp_path, [DAY])

        # Then
        assert len(tables["activities"]) == 3
        assert tables["tasks"] == tables["productivity_stats"] == []
        assert "2026-03-11" in capsys.readouterr().err

    def test_ignores_temporary_files(self, tmp_path):
        # Given
        write_day(tmp_path)
        (tmp_path / "events" / str(DAY) / "x.tmp").write_text("{")

        # When / Then
        assert len(read_tables(tmp_path, [DAY])["activities"]) == 3
