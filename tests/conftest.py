import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "money_forward"


@dataclass
class LakeEnv:
    inbox: Path
    lake_dir: Path
    pipelines_dir: Path

    @property
    def bucket_url(self) -> str:
        return self.inbox.as_uri()


@pytest.fixture(autouse=True)
def no_dlt_telemetry(monkeypatch) -> None:
    """Keep telemetry off as the repo's .dlt/config.toml does.

    That file is not read here: lake_env moves the working directory to an empty
    folder, and dlt looks for .dlt/ in the working directory.
    """
    monkeypatch.setenv("RUNTIME__DLTHUB_TELEMETRY", "false")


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
