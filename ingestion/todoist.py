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
import json
import os
import sys
from collections.abc import Iterable
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from zoneinfo import ZoneInfo

from dlt.sources.helpers.rest_client import RESTClient
from dlt.sources.helpers.rest_client.auth import BearerTokenAuth
from dlt.sources.helpers.rest_client.paginators import JSONResponseCursorPaginator
from requests import HTTPError

from ingestion.money_forward import default_lake_dir

BASE_URL = "https://api.todoist.com/api/v1/"
TOKEN_ENV = "TODOIST_API_TOKEN"

# Fixed, so that the days do not move when the pipeline runs on a UTC machine.
TIMEZONE = ZoneInfo("Asia/Tokyo")
ONE_DAY = dt.timedelta(days=1)
# The free plan answers 403 for activities older than this.
ACTIVITY_HISTORY = dt.timedelta(days=7)

# Raw keys. Events happened on a target day; a snapshot is the state when fetched.
EVENT_KEYS = ("activities", "completed_tasks")
SNAPSHOT_PATHS = {
    "stats": "tasks/completed/stats",
    "tasks": "tasks",
    "projects": "projects",
    "projects_archived": "projects/archived",
    "sections": "sections",
    "labels": "labels",
}
SNAPSHOT_KEYS = tuple(SNAPSHOT_PATHS)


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


def _get_pages(client: RESTClient, path: str, items_key: str = "results", **params: str) -> list[dict[str, Any]]:
    """Return the body of every page as the API sent it."""
    params = {"limit": 200, **params}
    return [page.response.json() for page in client.paginate(path, params=params, data_selector=items_key)]


def _is_beyond_plan(error: HTTPError) -> bool:
    if error.response.status_code != 403:
        return False
    try:
        return error.response.json()["error_tag"] == "PREMIUM_ONLY"
    except (ValueError, KeyError, TypeError):
        return False


def _fetch_events(client: RESTClient, day: dt.date, now: dt.datetime) -> dict[str, Any]:
    start, end = (time.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ") for time in day_window(day))
    activities = None
    if day_window(day)[0] >= now - ACTIVITY_HISTORY:
        try:
            activities = _get_pages(client, "activities", date_from=start, date_to=end)
        except HTTPError as e:
            if not _is_beyond_plan(e) or day == now.astimezone(TIMEZONE).date() - ONE_DAY:
                raise
    completed = _get_pages(client, "tasks/completed/by_completion_date", "items", since=start, until=end)
    return {"activities": activities, "completed_tasks": completed}


def _fetch_snapshot(client: RESTClient) -> dict[str, Any]:
    responses: dict[str, Any] = {}
    for key, path in SNAPSHOT_PATHS.items():
        if key == "stats":
            response = client.get(path)
            response.raise_for_status()
            responses[key] = [response.json()]
        else:
            responses[key] = _get_pages(client, path)
    # Never stored: personal, unused, or a key to the project.
    for stats in responses["stats"]:
        stats.pop("project_colors", None)
        stats.get("goals", {}).pop("user", None)
    for page in responses["projects"] + responses["projects_archived"]:
        for project in page.get("results", []):
            project.pop("public_key", None)
    return responses


def _write_raw(raw_dir: Path, kind: str, day: dt.date, now: dt.datetime, responses: dict[str, Any]) -> Path:
    """Write one raw file, readable only by its owner, so that it appears complete or not at all."""
    fetched_at = now.astimezone(dt.UTC)
    path = raw_dir / kind / str(day) / f"{fetched_at:%Y%m%dT%H%M%SZ}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = {"fetched_at": fetched_at.isoformat(), "date": str(day), "responses": responses}
    with NamedTemporaryFile("w", dir=path.parent, suffix=".tmp", encoding="utf-8") as file:
        json.dump(content, file, ensure_ascii=False)
        file.flush()
        os.link(file.name, path)  # unlike a rename, fails if the path exists
    return path


def fetch(days: list[dt.date], raw_dir: Path, token: str, now: dt.datetime) -> list[Path]:
    """Save the responses for the target days and, if yesterday is one, the current state."""
    client = RESTClient(
        BASE_URL,
        auth=BearerTokenAuth(token),
        paginator=JSONResponseCursorPaginator(cursor_path="next_cursor", cursor_param="cursor"),
    )
    today = now.astimezone(TIMEZONE).date()
    written = []
    without_activities = []
    # Newest first: what is lost soonest is saved even if a long run stops halfway.
    for day in sorted(days, reverse=True):
        events = _fetch_events(client, day, now)
        written.append(_write_raw(raw_dir, "events", day, now, events))
        if events["activities"] is None:
            without_activities.append(day)
        if day == today - ONE_DAY:
            written.append(_write_raw(raw_dir, "snapshots", today, now, _fetch_snapshot(client)))
    if without_activities:
        print(f"activities are no longer available for: {format_days(without_activities)}", file=sys.stderr)
    return written


def default_raw_dir() -> Path:
    return default_lake_dir() / "raw" / "todoist"


def main(argv: list[str] | None = None) -> int:
    now = dt.datetime.now(TIMEZONE)
    command, days = parse_args(sys.argv[1:] if argv is None else argv, now.date())
    if command != "fetch":
        print(f"{command} is not implemented yet; use fetch", file=sys.stderr)
        return 2
    token = os.environ.get(TOKEN_ENV)
    if not token:
        print(f"{TOKEN_ENV} is not set", file=sys.stderr)
        return 2
    raw_dir = default_raw_dir()
    print(f"saved {len(fetch(days, raw_dir, token, now))} raw files under {raw_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
