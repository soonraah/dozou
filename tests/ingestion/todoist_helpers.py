"""Constants and helpers shared by the Todoist tests and their conftest.

``responses.json`` holds fictional API responses: the events of DAY and the state
seen on the next morning, as a list of pages for each raw key.
"""

import datetime as dt
import json
from pathlib import Path

from ingestion.todoist import EVENT_KEYS, SNAPSHOT_KEYS, TIMEZONE

FIXTURE = Path(__file__).parent.parent / "fixtures" / "todoist" / "responses.json"
DAY = dt.date(2026, 3, 10)
NEXT_DAY = dt.date(2026, 3, 11)  # the snapshot date that belongs to DAY
NOW = dt.datetime(2026, 3, 11, 6, 0, tzinfo=TIMEZONE)
FETCHED_AT = "20260310T210000Z"  # NOW in UTC, as in the raw file names
TOKEN = "fixture-token-value"


def responses() -> dict[str, list]:
    """A fresh copy, so that a test can change it."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def write_raw(raw_dir: Path, kind: str, date: dt.date | str, fetched_at: str = FETCHED_AT, **overrides) -> Path:
    """Write a raw file of the fixture as fetch would, with some raw keys replaced."""
    pages = responses()
    for stats in pages["stats"]:
        del stats["project_colors"], stats["goals"]["user"]
    for page in pages["projects"] + pages["projects_archived"]:
        for project in page["results"]:
            del project["public_key"]
    keys = EVENT_KEYS if kind == "events" else SNAPSHOT_KEYS
    content = {
        "fetched_at": dt.datetime.strptime(fetched_at, "%Y%m%dT%H%M%S%z").isoformat(),
        "date": str(date),
        "responses": {key: pages[key] for key in keys} | overrides,
    }
    path = raw_dir / kind / str(date) / f"{fetched_at}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return path
