from dataclasses import dataclass
from pathlib import Path

import pytest
from dbt.cli.main import dbtRunner, dbtRunnerResult
from dbt_helpers import PROJECT_DIR


@dataclass
class DbtEnv:
    project_dir: Path
    lake_dir: Path
    work_dir: Path

    def dbt(self, *args: str) -> dbtRunnerResult:
        """Run dbt on project_dir. dbt_env points its target/ and logs/ at work_dir."""
        return dbtRunner().invoke(
            [*args, "--project-dir", str(self.project_dir), "--profiles-dir", str(self.project_dir)]
        )


@pytest.fixture
def dbt_env(tmp_path, monkeypatch) -> DbtEnv:
    """An empty lake in tmp_path, named by DOZOU_LAKE_DIR as the profile reads it."""
    lake_dir = tmp_path / "lake"
    lake_dir.mkdir()
    monkeypatch.setenv("DOZOU_LAKE_DIR", str(lake_dir))
    # Anything dbt writes relative to the working directory lands here, not in the repo.
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    # Not --target-path / --log-path: `dbt debug` rejects them.
    work_dir = tmp_path / "dbt"
    monkeypatch.setenv("DBT_TARGET_PATH", str(work_dir / "target"))
    monkeypatch.setenv("DBT_LOG_PATH", str(work_dir / "logs"))
    return DbtEnv(project_dir=PROJECT_DIR, lake_dir=lake_dir, work_dir=work_dir)
