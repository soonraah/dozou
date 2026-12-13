"""Load Todoist data into the bronze layer of the local DuckLake, one day at a time.

``fetch`` saves the API responses for the target days as raw files, and ``load``
validates those files and merges them into the lake. A target day is a finished
day in Asia/Tokyo; the default is yesterday. See
``docs/superpowers/specs/2026-12-13-todoist-ingest-design.md``.

Usage (run by a human; agents do not call the real API or read the raw files)::

    uv run python -m ingestion.todoist [fetch|load] [--date D | --from D --to D]
"""

from __future__ import annotations

import argparse
import datetime as dt
from collections.abc import Iterable
from zoneinfo import ZoneInfo

# Fixed, so that the days do not move when the pipeline runs on a UTC machine.
TIMEZONE = ZoneInfo("Asia/Tokyo")
ONE_DAY = dt.timedelta(days=1)


def parse_args(argv: list[str], today: dt.date) -> tuple[str, list[dt.date]]:
    """Return the command and the target days, oldest first."""
    parser = argparse.ArgumentParser(prog="python -m ingestion.todoist")
    parser.add_argument("command", nargs="?", choices=["run", "fetch", "load"], default="run")
    parser.add_argument("--date", type=dt.date.fromisoformat, help="one target day (default: yesterday)")
    parser.add_argument("--from", dest="start", type=dt.date.fromisoformat, help="first target day")
    parser.add_argument("--to", dest="end", type=dt.date.fromisoformat, help="last target day, included")
    args = parser.parse_args(argv)
    if args.date and (args.start or args.end):
        parser.error("use either --date or --from and --to")
    if bool(args.start) != bool(args.end):
        parser.error("--from and --to go together")
    start = args.start or args.date or today - ONE_DAY
    end = args.end or start
    if start > end:
        parser.error("--from is after --to")
    if end >= today:
        parser.error(f"{end} is not over yet in {TIMEZONE}")
    return args.command, [start + ONE_DAY * i for i in range((end - start).days + 1)]


def day_window(day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """Start (included) and end (excluded) of the day."""
    return tuple(dt.datetime.combine(d, dt.time(), TIMEZONE) for d in (day, day + ONE_DAY))


def format_days(days: Iterable[dt.date]) -> str:
    """Shorten runs of consecutive days to ``first..last``."""
    runs: list[list[dt.date]] = []
    for day in sorted(days):
        if runs and day - runs[-1][-1] == ONE_DAY:
            runs[-1].append(day)
        else:
            runs.append([day])
    return ", ".join(str(run[0]) if len(run) == 1 else f"{run[0]}..{run[-1]}" for run in runs)
