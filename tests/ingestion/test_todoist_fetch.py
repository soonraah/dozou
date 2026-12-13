"""Tests of fetching Todoist data into raw files, with the HTTP layer replaced."""

import datetime as dt
import json
import logging
import stat

import pytest
from requests import HTTPError
from todoist_helpers import DAY, FETCHED_AT, NOW, TOKEN

from ingestion.todoist import TIMEZONE, TOKEN_ENV, day_window, fetch, main

PREMIUM_ONLY = {"error_tag": "PREMIUM_ONLY", "error": "Premium only feature"}
EVENT_FILE = f"events/2026-03-10/{FETCHED_AT}.json"
SNAPSHOT_FILE = f"snapshots/2026-03-11/{FETCHED_AT}.json"


def files(raw_dir) -> list[str]:
    return sorted(str(path.relative_to(raw_dir)) for path in raw_dir.rglob("*") if path.is_file())


def read(raw_dir, name: str) -> dict:
    return json.loads((raw_dir / name).read_text(encoding="utf-8"))


class TestFetch:
    @pytest.mark.criterion("todoist-ingest", "2.1")
    def test_saves_every_page_in_one_file_per_kind(self, tmp_path, todoist_api):
        # When
        written = fetch([DAY], tmp_path, TOKEN, NOW)

        # Then
        assert files(tmp_path) == [EVENT_FILE, SNAPSHOT_FILE]
        assert written == [tmp_path / EVENT_FILE, tmp_path / SNAPSHOT_FILE]

        events = read(tmp_path, EVENT_FILE)
        assert events["date"] == "2026-03-10"
        assert dt.datetime.fromisoformat(events["fetched_at"]) == NOW
        assert events["responses"] == {key: todoist_api.pages[key] for key in ("activities", "completed_tasks")}
        assert len(events["responses"]["activities"]) == 2

        snapshot = read(tmp_path, SNAPSHOT_FILE)
        assert snapshot["date"] == "2026-03-11"
        assert set(snapshot["responses"]) == {"stats", "tasks", "projects", "projects_archived", "sections", "labels"}
        assert snapshot["responses"]["tasks"] == todoist_api.pages["tasks"]

        lists = [query for path, query in todoist_api.requests if path != "tasks/completed/stats"]
        assert {query["limit"] for query in lists} == {"200"}
        assert stat.S_IMODE((tmp_path / EVENT_FILE).stat().st_mode) == 0o600

    @pytest.mark.criterion("todoist-ingest", "2.2")
    def test_keeps_only_complete_files_when_an_endpoint_fails(self, tmp_path, todoist_api):
        # Given
        todoist_api.fail("labels", 400)

        # When
        with pytest.raises(HTTPError, match="400"):
            fetch([DAY], tmp_path, TOKEN, NOW)

        # Then
        assert files(tmp_path) == [EVENT_FILE]

    @pytest.mark.criterion("todoist-ingest", "2.3")
    def test_drops_the_excluded_values(self, tmp_path, todoist_api):
        # When
        fetch([DAY], tmp_path, TOKEN, NOW)

        # Then
        text = "".join((tmp_path / name).read_text(encoding="utf-8") for name in files(tmp_path))
        for excluded in ("fixture-public-key", "public_key", "Fixture Name", "project_colors"):
            assert excluded not in text
        assert read(tmp_path, SNAPSHOT_FILE)["responses"]["stats"][0]["goals"]["daily_goal"] == 5

    @pytest.mark.criterion("todoist-ingest", "2.4")
    def test_requests_each_day_from_midnight_in_tokyo(self, tmp_path, todoist_api):
        # Given
        days = [dt.date(2026, 3, 9), DAY]

        # When
        fetch(days, tmp_path, TOKEN, NOW)

        # Then
        expected = [day_window(DAY), day_window(dt.date(2026, 3, 9))]
        for path, first, last in (
            ("activities", "date_from", "date_to"),
            ("tasks/completed/by_completion_date", "since", "until"),
        ):
            asked = [query for query in todoist_api.asked(path) if "cursor" not in query]
            windows = [tuple(dt.datetime.fromisoformat(query[name]) for name in (first, last)) for query in asked]
            assert windows == expected

    @pytest.mark.criterion("todoist-ingest", "2.6")
    def test_skips_snapshots_when_yesterday_is_not_included(self, tmp_path, todoist_api):
        # When
        fetch([dt.date(2026, 3, 8)], tmp_path, TOKEN, NOW)

        # Then
        assert files(tmp_path) == [f"events/2026-03-08/{FETCHED_AT}.json"]
        assert {path for path, _ in todoist_api.requests} == {"activities", "tasks/completed/by_completion_date"}

    @pytest.mark.criterion("todoist-ingest", "2.7")
    def test_skips_activities_older_than_seven_days(self, tmp_path, todoist_api, capsys):
        # Given
        midnight = dt.datetime(2026, 3, 11, tzinfo=TIMEZONE)
        days = [dt.date(2026, 3, 3), dt.date(2026, 3, 4)]  # 3/4 starts exactly 7 days before

        # When
        too_old, oldest = sorted(fetch(days, tmp_path, TOKEN, midnight))

        # Then
        assert json.loads(too_old.read_text())["responses"] == {"activities": None, "completed_tasks": [{"items": []}]}
        assert json.loads(oldest.read_text())["responses"]["activities"] == [{"results": []}]
        assert len(todoist_api.asked("activities")) == 1
        assert len(todoist_api.asked("tasks/completed/by_completion_date")) == 2
        err = capsys.readouterr().err
        assert "2026-03-03" in err
        assert "2026-03-04" not in err

    @pytest.mark.criterion("todoist-ingest", "2.7")
    def test_records_missing_activities_when_the_plan_forbids_them(self, tmp_path, todoist_api, capsys):
        # Given
        todoist_api.fail("activities", 403, PREMIUM_ONLY)

        # When
        (path,) = fetch([dt.date(2026, 3, 8)], tmp_path, TOKEN, NOW)

        # Then
        assert json.loads(path.read_text())["responses"]["activities"] is None
        assert "2026-03-08" in capsys.readouterr().err

    @pytest.mark.criterion("todoist-ingest", "2.7")
    @pytest.mark.parametrize(
        ("day", "body"),
        [
            (DAY, PREMIUM_ONLY),  # yesterday is always within the plan
            (dt.date(2026, 3, 8), {"error_tag": "FORBIDDEN"}),  # not about the plan
        ],
    )
    def test_fails_when_activities_are_forbidden(self, tmp_path, todoist_api, day, body):
        # Given
        todoist_api.fail("activities", 403, body)

        # When
        with pytest.raises(HTTPError, match="403"):
            fetch([day], tmp_path, TOKEN, NOW)

        # Then
        assert files(tmp_path) == []

    @pytest.mark.criterion("todoist-ingest", "2.7")
    def test_reports_where_it_stopped(self, tmp_path, todoist_api, capsys):
        # Given
        days = [dt.date(2026, 3, day) for day in (1, 2, 3)]
        todoist_api.fail("tasks/completed/by_completion_date", 400, day=dt.date(2026, 3, 2))

        # When
        with pytest.raises(HTTPError, match="400"):
            fetch(days, tmp_path, TOKEN, NOW)

        # Then
        assert files(tmp_path) == [f"events/2026-03-03/{FETCHED_AT}.json"]
        err = capsys.readouterr().err
        assert "stopped at 2026-03-02" in err
        assert "no longer available for: 2026-03-03" in err

    @pytest.mark.criterion("todoist-ingest", "2.8")
    def test_hides_the_token_when_unauthorized(self, tmp_path, todoist_api, capfd, caplog, monkeypatch):
        # Given
        todoist_api.fail("activities", 401, {"error_tag": "UNAUTHORIZED"})
        monkeypatch.setattr(logging.getLogger("dlt"), "propagate", True)
        caplog.set_level(logging.DEBUG)
        caplog.set_level(logging.DEBUG, logger="dlt")

        # When
        with pytest.raises(HTTPError, match="401") as error:
            fetch([DAY], tmp_path, TOKEN, NOW)

        # Then
        assert todoist_api.headers[0]["Authorization"] == f"Bearer {TOKEN}"
        assert "activities" in caplog.text  # dlt did log the request
        out, err = capfd.readouterr()
        for text in (str(error.value), out, err, caplog.text):
            assert TOKEN not in text

    def test_refuses_to_overwrite_a_raw_file(self, tmp_path, todoist_api):
        # Given
        fetch([DAY], tmp_path, TOKEN, NOW)
        before = read(tmp_path, EVENT_FILE)
        todoist_api.pages["activities"] = [{"results": [], "next_cursor": None}]

        # When
        with pytest.raises(FileExistsError, match=FETCHED_AT):
            fetch([DAY], tmp_path, TOKEN, NOW)

        # Then
        assert read(tmp_path, EVENT_FILE) == before
        assert files(tmp_path) == [EVENT_FILE, SNAPSHOT_FILE]

    def test_accepts_stats_without_goals(self, tmp_path, todoist_api):
        # Given
        todoist_api.pages["stats"][0]["goals"] = None

        # When
        fetch([DAY], tmp_path, TOKEN, NOW)

        # Then
        assert read(tmp_path, SNAPSHOT_FILE)["responses"]["stats"][0]["goals"] is None


@pytest.mark.usefixtures("todoist_main_env")
class TestMain:
    @pytest.mark.criterion("todoist-ingest", "2.8")
    @pytest.mark.parametrize(
        "token",
        [
            "",  # empty
            "secret value",  # a space inside
            "secret\nvalue",  # two lines
        ],
    )
    def test_rejects_an_unusable_token_without_showing_it(self, todoist_api, capsys, monkeypatch, token):
        # Given
        monkeypatch.setenv(TOKEN_ENV, token)

        # When
        code = main(["fetch"])

        # Then
        assert code == 2
        err = capsys.readouterr().err
        assert TOKEN_ENV in err
        assert "secret" not in err
        assert todoist_api.requests == []

    @pytest.mark.criterion("todoist-ingest", "2.8")
    def test_ignores_a_newline_around_the_token(self, todoist_api, monkeypatch):
        # Given
        monkeypatch.setenv(TOKEN_ENV, f"{TOKEN}\n")

        # When
        code = main(["fetch"])

        # Then
        assert code == 0
        assert todoist_api.headers[0]["Authorization"] == f"Bearer {TOKEN}"

    def test_fails_without_a_token(self, todoist_api, capsys, monkeypatch):
        # Given
        monkeypatch.delenv(TOKEN_ENV)

        # When
        code = main(["fetch"])

        # Then
        assert code == 2
        assert TOKEN_ENV in capsys.readouterr().err
        assert todoist_api.requests == []
