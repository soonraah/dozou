import datetime as dt
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
import requests
from money_forward_helpers import FIXTURES
from todoist_helpers import DAY, NOW, TOKEN, responses

from ingestion.todoist import BASE_URL, TIMEZONE, TOKEN_ENV

TODOIST_PATHS = {
    "activities": "activities",
    "tasks/completed/by_completion_date": "completed_tasks",
    "tasks/completed/stats": "stats",
    "tasks": "tasks",
    "projects": "projects",
    "projects/archived": "projects_archived",
    "sections": "sections",
    "labels": "labels",
}


@dataclass
class LakeEnv:
    inbox: Path
    lake_dir: Path
    pipelines_dir: Path

    @property
    def bucket_url(self) -> str:
        return self.inbox.as_uri()


@pytest.fixture
def lake_env(tmp_path, monkeypatch) -> LakeEnv:
    """An inbox holding copies of the fixtures, and an empty lake, all in tmp_path."""
    inbox = tmp_path / "inbox"
    shutil.copytree(FIXTURES, inbox)
    # Anything written relative to the working directory would land here, not in
    # the repo; the tests check that nothing does.
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    return LakeEnv(
        inbox=inbox,
        lake_dir=tmp_path / "lake",
        pipelines_dir=tmp_path / "pipelines",
    )


@dataclass
class TodoistApi:
    """Stands in for the Todoist API and records what was asked of it."""

    pages: dict[str, list] = field(default_factory=responses)
    requests: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    headers: list[dict[str, str]] = field(default_factory=list)
    failures: dict[tuple[str, dt.date | None], tuple[int, dict]] = field(default_factory=dict)

    def fail(self, path: str, status: int, body: dict | None = None, day: dt.date | None = None) -> None:
        """Answer path with an error, only for one target day if day is given."""
        self.failures[path, day] = (status, body or {})

    def asked(self, path: str) -> list[dict[str, str]]:
        return [query for asked_path, query in self.requests if asked_path == path]

    def answer(self, url: str) -> tuple[int, dict]:
        assert url.startswith(BASE_URL), url
        path = urlsplit(url).path.removeprefix(urlsplit(BASE_URL).path)
        query = dict(parse_qsl(urlsplit(url).query))
        self.requests.append((path, query))
        start = query.get("date_from") or query.get("since")
        day = dt.datetime.fromisoformat(start).astimezone(TIMEZONE).date() if start else None
        for key in ((path, day), (path, None)):
            if key in self.failures:
                return self.failures[key]
        pages = self.pages[TODOIST_PATHS[path]]
        if day not in (None, DAY):
            return 200, {name: [] for name in pages[0] if name != "next_cursor"}
        if "cursor" not in query:
            return 200, pages[0]
        cursors = [page.get("next_cursor") for page in pages]
        return 200, pages[cursors.index(query["cursor"]) + 1]


@pytest.fixture
def todoist_api(monkeypatch) -> TodoistApi:
    """Replace the network below requests and dlt's client, which stay real."""
    api = TodoistApi()

    def send(adapter, request, **kwargs):
        api.headers.append(dict(request.headers))
        response = requests.Response()
        response.status_code, body = api.answer(request.url)
        response._content = json.dumps(body).encode()
        response.url = request.url
        response.request = request
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return api


@pytest.fixture
def todoist_raw_dir(tmp_path, monkeypatch):
    # dlt looks for .dlt/ in the working directory; keep the repo's out of the tests.
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    return tmp_path / "lake" / "raw" / "todoist"


@pytest.fixture
def todoist_lake_dir(tmp_path):
    return tmp_path / "lake"


@pytest.fixture
def todoist_main_env(todoist_lake_dir, todoist_raw_dir, monkeypatch) -> None:
    """Point main() at the lake in tmp_path, on the morning after DAY."""
    monkeypatch.setenv("DOZOU_LAKE_DIR", str(todoist_lake_dir))
    monkeypatch.setenv(TOKEN_ENV, TOKEN)
    monkeypatch.setattr("ingestion.todoist._now", lambda: NOW)
