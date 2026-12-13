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
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any
from zoneinfo import ZoneInfo

import dlt
from dlt.destinations.exceptions import DatabaseUndefinedRelation
from dlt.sources.helpers.rest_client import RESTClient
from dlt.sources.helpers.rest_client.auth import BearerTokenAuth
from dlt.sources.helpers.rest_client.paginators import JSONResponseCursorPaginator
from requests import HTTPError

from ingestion.money_forward import default_lake_dir, lake_destination

PIPELINE_NAME = "dozou_todoist"
DATASET_NAME = "brz_todoist"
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


def _columns(**names_by_type: str) -> dict[str, str]:
    return {name: data_type for data_type, names in names_by_type.items() for name in names.split()}


_TASK_COLUMNS = _columns(
    text="id user_id project_id section_id parent_id added_by_uid assigned_by_uid responsible_uid completed_by_uid"
    " content description order_key",
    bigint="priority child_order day_order note_count completed_count postponed_count",
    bool="checked is_deleted is_collapsed",
    timestamp="added_at updated_at completed_at",
    json="labels due deadline duration",
)
# Table -> column (the name of the key in the API) -> dlt data type.
COLUMNS: dict[str, dict[str, str]] = {
    "activities": _columns(
        timestamp="event_date",
        # The API sends id as an integer that does not fit in 64 bits.
        text="id extra_data_id object_type object_id event_type parent_project_id parent_item_id initiator_id",
        json="extra_data",
    ),
    "completed_tasks": _TASK_COLUMNS,
    "productivity_stats": _columns(
        bigint="completed_count",
        double="karma karma_last_update",
        text="karma_trend",
        json="days_items week_items karma_graph_data karma_update_reasons goals",
    ),
    "tasks": _TASK_COLUMNS,
    "projects": _columns(
        text="id name description color icon parent_id creator_uid role view_style order_key default_order_key",
        bigint="child_order default_order",
        bool="is_archived is_deleted is_favorite is_frozen is_shared is_collapsed inbox_project can_assign_tasks"
        " can_comment public_access",
        timestamp="created_at updated_at",
        json="access",
    ),
    "sections": _columns(
        text="id user_id project_id name description order_key",
        bigint="section_order",
        bool="is_archived is_deleted is_collapsed",
        timestamp="added_at updated_at archived_at",
    ),
    "labels": _columns(text="id name color order_key", bigint="order", bool="is_favorite"),
}
PRIMARY_KEYS = {
    "activities": ["id"],
    "completed_tasks": ["id", "completed_at"],
    "productivity_stats": ["snapshot_date"],
    "tasks": ["snapshot_date", "id"],
    "projects": ["snapshot_date", "id"],
    "sections": ["snapshot_date", "id"],
    "labels": ["snapshot_date", "id"],
}
EVENT_TIMES = {"activities": "event_date", "completed_tasks": "completed_at"}
# Raw keys whose table has another name.
_TABLES = {"stats": "productivity_stats", "projects_archived": "projects"}


class TodoistFormatError(ValueError):
    """A raw file does not hold what this pipeline expects. The message never shows values."""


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
        (stats.get("goals") or {}).pop("user", None)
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
    try:
        # Newest first: what is lost soonest is saved even if a long run stops halfway.
        for day in sorted(days, reverse=True):
            try:
                events = _fetch_events(client, day, now)
                written.append(_write_raw(raw_dir, "events", day, now, events))
                if events["activities"] is None:
                    without_activities.append(day)
                if day == today - ONE_DAY:
                    written.append(_write_raw(raw_dir, "snapshots", today, now, _fetch_snapshot(client)))
            except Exception:
                print(f"stopped at {day}; the later days were saved but not loaded", file=sys.stderr)
                raise
    finally:
        if without_activities:
            print(f"activities are no longer available for: {format_days(without_activities)}", file=sys.stderr)
    return written


def _convert(value: Any, data_type: str) -> Any:
    is_int = isinstance(value, int) and not isinstance(value, bool)
    if data_type == "text" and (isinstance(value, str) or is_int):
        return str(value)
    if data_type == "bigint" and is_int and -(2**63) <= value < 2**63:
        return value
    if data_type == "double" and (isinstance(value, float) or is_int):
        return float(value)
    if data_type == "bool" and isinstance(value, bool):
        return value
    if data_type == "json" and isinstance(value, (dict, list)):
        return value
    if data_type == "timestamp" and isinstance(value, str):
        time = dt.datetime.fromisoformat(value)
        if time.tzinfo:
            return time.astimezone(dt.UTC)
    raise ValueError


def _convert_row(table: str, item: Any, where: str) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TodoistFormatError(f"{where}: not an object")
    required = {*PRIMARY_KEYS[table], EVENT_TIMES.get(table)}
    row = {}
    for column, data_type in COLUMNS[table].items():
        value = item.get(column)
        if value is None and column in required:
            raise TodoistFormatError(f"{where}: column {column}: missing or null")
        try:
            row[column] = None if value is None else _convert(value, data_type)
        except (ValueError, OverflowError):
            # "from None": the original message can quote the value.
            raise TodoistFormatError(f"{where}: column {column}: not a valid {data_type}") from None
    return row


def _read_raw(path: Path, name: str, day: dt.date) -> dict[str, Any]:
    try:
        content = json.loads(path.read_bytes())
    except ValueError:
        raise TodoistFormatError(f"{name}: not JSON") from None
    if not isinstance(content, dict) or content.get("date") != str(day):
        raise TodoistFormatError(f"{name}: date is not {day}")
    if not isinstance(content.get("responses"), dict):
        raise TodoistFormatError(f"{name}: responses is missing")
    return content["responses"]


def _items(responses: dict[str, Any], key: str, name: str) -> list[Any]:
    """Join the pages of one raw key."""
    if key == "activities" and key in responses and responses[key] is None:
        return []  # no longer available when fetched
    pages = responses.get(key)
    if not isinstance(pages, list):
        raise TodoistFormatError(f"{name}: {key}: no pages")
    if key == "stats":
        return pages
    items_key = "items" if key == "completed_tasks" else "results"
    items = []
    for page_no, page in enumerate(pages, start=1):
        if not isinstance(page, dict) or not isinstance(page.get(items_key), list):
            raise TodoistFormatError(f"{name}: {key}: page {page_no}: {items_key} is missing")
        items.extend(page[items_key])
    return items


def read_tables(raw_dir: Path, days: list[dt.date]) -> dict[str, list[dict[str, Any]]]:
    """Validate and convert the raw files of the target days. Raise before returning anything on error."""
    tables: dict[str, dict[tuple, dict[str, Any]]] = {table: {} for table in COLUMNS}
    unknown: set[tuple[str, str]] = set()

    def add(path: Path, day: dt.date, keys: tuple[str, ...]) -> None:
        name = path.relative_to(raw_dir).as_posix()
        responses = _read_raw(path, name, day)
        for key in keys:
            table = _TABLES.get(key, key)
            for row_no, item in enumerate(_items(responses, key, name), start=1):
                where = f"{name}: {key}: row {row_no}"
                row = _convert_row(table, item, where)
                unknown.update((table, extra) for extra in item.keys() - row.keys())
                if table in EVENT_TIMES:
                    start, end = day_window(day)
                    if not start <= row[EVENT_TIMES[table]] < end:
                        raise TodoistFormatError(f"{where}: column {EVENT_TIMES[table]}: outside {day}")
                else:
                    row["snapshot_date"] = day
                row["_source_file_name"] = name
                # A later row replaces an earlier one with the same key.
                tables[table][tuple(row[column] for column in PRIMARY_KEYS[table])] = row

    without_snapshot = []
    for day in days:
        # File names sort by the time of the fetch.
        event_files = sorted((raw_dir / "events" / str(day)).glob("*.json"))
        if not event_files:
            raise TodoistFormatError(f"events/{day}: no raw file; run fetch for this day first")
        for path in event_files:
            # All of them: a refetch after a week no longer has the activities.
            add(path, day, EVENT_KEYS)
        # The state at the end of a day was fetched on the next day.
        snapshot_date = day + ONE_DAY
        snapshot_files = sorted((raw_dir / "snapshots" / str(snapshot_date)).glob("*.json"))
        if snapshot_files:
            add(snapshot_files[-1], snapshot_date, SNAPSHOT_KEYS)
        else:
            without_snapshot.append(snapshot_date)

    if without_snapshot:
        print(f"no snapshot was fetched on: {format_days(without_snapshot)}", file=sys.stderr)
    for table, key in sorted(unknown):
        print(f"{table}: key {key!r} is not loaded; add it to COLUMNS to keep it", file=sys.stderr)
    return {table: list(rows.values()) for table, rows in tables.items()}


def _resource(table: str, rows: list[dict[str, Any]]) -> Any:
    types = COLUMNS[table] | {"_source_file_name": "text"}
    if "snapshot_date" in PRIMARY_KEYS[table]:
        types["snapshot_date"] = "date"
    return dlt.resource(
        rows,
        name=table,
        primary_key=PRIMARY_KEYS[table],
        # Replacing whole days drops what a later fetch on the same day no longer has.
        merge_key="snapshot_date" if PRIMARY_KEYS[table] == ["snapshot_date", "id"] else None,
        write_disposition={"disposition": "merge", "strategy": "delete-insert"},
        columns={name: {"data_type": data_type} for name, data_type in types.items()},
    )


def _count_rows(pipeline: dlt.Pipeline) -> dict[str, int | None]:
    """Row count of each table, or None for a table that never had a row."""
    counts: dict[str, int | None] = {}
    with pipeline.sql_client() as client:
        for table in COLUMNS:
            try:
                counts[table] = client.execute_sql(f"SELECT count(*) FROM {table}")[0][0]
            except DatabaseUndefinedRelation:
                counts[table] = None
    return counts


def load(days: list[dt.date], raw_dir: Path, lake_dir: Path) -> dict[str, int | None]:
    """Merge the raw files of the target days into the lake and return the row counts."""
    tables = read_tables(raw_dir, days)  # raises before anything is written
    # A fresh working directory: with packages left by a failed run, dlt would
    # load those and silently ignore the rows given here.
    with TemporaryDirectory() as pipelines_dir:
        pipeline = dlt.pipeline(
            pipeline_name=PIPELINE_NAME,
            destination=lake_destination(lake_dir),
            dataset_name=DATASET_NAME,
            pipelines_dir=pipelines_dir,
        )
        pipeline.run([_resource(table, rows) for table, rows in tables.items()]).raise_on_failed_jobs()
        return _count_rows(pipeline)


def default_raw_dir() -> Path:
    return default_lake_dir() / "raw" / "todoist"


def _now() -> dt.datetime:
    return dt.datetime.now(TIMEZONE)


def main(argv: list[str] | None = None) -> int:
    now = _now()
    command, days = parse_args(sys.argv[1:] if argv is None else argv, now.date())
    raw_dir = default_raw_dir()
    if command != "load":
        token = os.environ.get(TOKEN_ENV, "").strip()
        # An invalid header value would be quoted, token and all, in the error.
        if not re.fullmatch(r"[!-~]+", token):
            print(f"{TOKEN_ENV} is not set to a token", file=sys.stderr)
            return 2
        print(f"saved {len(fetch(days, raw_dir, token, now))} raw files under {raw_dir}")
    if command != "fetch":
        lake_dir = default_lake_dir()
        for table, n in load(days, raw_dir, lake_dir).items():
            print(f"{DATASET_NAME}.{table}: {'no table yet' if n is None else f'{n} rows'}")
        print(f"lake: {lake_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
