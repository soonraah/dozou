"""Constants and helpers shared by the Todoist tests and their conftest.

``responses.json`` holds fictional API responses: the events of DAY and the state
seen on the next morning, as a list of pages for each raw key.
"""

import datetime as dt
import json
from pathlib import Path

from ingestion.todoist import TIMEZONE

FIXTURE = Path(__file__).parent.parent / "fixtures" / "todoist" / "responses.json"
DAY = dt.date(2026, 3, 10)
NOW = dt.datetime(2026, 3, 11, 6, 0, tzinfo=TIMEZONE)
FETCHED_AT = "20260310T210000Z"  # NOW in UTC, as in the raw file names
TOKEN = "fixture-token-value"


def responses() -> dict[str, list]:
    """A fresh copy, so that a test can change it."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))
