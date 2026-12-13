"""Tests of how the Todoist pipeline turns its arguments into target days."""

import datetime as dt

import pytest

from ingestion.todoist import day_window, format_days, parse_args

TODAY = dt.date(2026, 3, 11)


class TestParseArgs:
    @pytest.mark.criterion("todoist-ingest", "2.4")
    def test_defaults_to_running_yesterday(self):
        # When
        command, days = parse_args([], TODAY)

        # Then
        assert command == "run"
        assert days == [dt.date(2026, 3, 10)]

    @pytest.mark.criterion("todoist-ingest", "2.4")
    @pytest.mark.parametrize(
        ("argv", "expected"),
        [
            # one day
            (["fetch", "--date", "2026-03-01"], ("fetch", [dt.date(2026, 3, 1)])),
            # both ends are included, across a month end
            (
                ["load", "--from", "2026-02-27", "--to", "2026-03-01"],
                ("load", [dt.date(2026, 2, 27), dt.date(2026, 2, 28), dt.date(2026, 3, 1)]),
            ),
        ],
    )
    def test_selects_the_requested_days(self, argv, expected):
        # When / Then
        assert parse_args(argv, TODAY) == expected

    @pytest.mark.criterion("todoist-ingest", "2.5")
    @pytest.mark.parametrize(
        "argv",
        [
            ["--date", "2026-03-11"],  # today is not over
            ["--from", "2026-03-01", "--to", "2026-03-11"],  # the range reaches today
            ["--from", "2026-03-02", "--to", "2026-03-01"],  # reversed
            ["--date", "2026-03-01", "--from", "2026-03-01"],  # two ways at once
            ["--from", "2026-03-01"],  # no end
            ["--to", "2026-03-01"],  # no start
            ["--date", "2026-13-01"],  # not a date
        ],
    )
    def test_rejects_invalid_days(self, argv):
        # When
        with pytest.raises(SystemExit) as error:
            parse_args(argv, TODAY)

        # Then
        assert error.value.code == 2


class TestDayWindow:
    @pytest.mark.criterion("todoist-ingest", "2.4")
    def test_covers_one_day_in_tokyo(self):
        # When
        start, end = day_window(dt.date(2026, 3, 10))

        # Then
        assert start == dt.datetime(2026, 3, 9, 15, tzinfo=dt.UTC)
        assert end == dt.datetime(2026, 3, 10, 15, tzinfo=dt.UTC)


class TestFormatDays:
    def test_joins_consecutive_days(self):
        # Given
        days = [dt.date(2026, 3, day) for day in (1, 2, 3, 5)]

        # When / Then
        assert format_days(days) == "2026-03-01..2026-03-03, 2026-03-05"
