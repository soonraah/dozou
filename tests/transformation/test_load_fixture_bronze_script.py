"""Running tests/transformation/load_fixture_bronze.py as a script, as init.sh and the README do."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from dbt_helpers import bronze_rows, connect_lake

from ingestion.todoist import COLUMNS as TODOIST_COLUMNS
from tests.transformation.load_fixture_bronze import load_fixture_bronze

SCRIPT = Path(__file__).resolve().parent / "load_fixture_bronze.py"


def run_script(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    """Run the script in tmp_path/cwd, with HOME in tmp_path so dlt never touches ~/.dlt/."""
    cwd = tmp_path / "cwd"
    cwd.mkdir(exist_ok=True)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    # Without the installed extensions DuckDB downloads them, and it cannot parse the sandbox's proxy URL.
    (home / ".duckdb").mkdir()
    (home / ".duckdb" / "extensions").symlink_to(Path.home() / ".duckdb" / "extensions")
    env = {key: value for key, value in os.environ.items() if key != "DOZOU_LAKE_DIR"}
    env["HOME"] = str(home)
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, env=env, capture_output=True, text=True)


class TestMain:
    @pytest.mark.criterion("fixture-bronze-loader", "2")
    def test_loads_the_fixtures_into_the_bronze_of_the_lake(self, tmp_path, monkeypatch):
        # Given
        monkeypatch.chdir(tmp_path)
        load_fixture_bronze(tmp_path / "expected", tmp_path / "work")

        # When
        result = run_script(tmp_path, "lake")

        # Then
        assert result.returncode == 0, result.stderr
        assert bronze_rows(connect_lake(tmp_path / "cwd" / "lake")) == bronze_rows(connect_lake(tmp_path / "expected"))

    @pytest.mark.criterion("fixture-bronze-loader", "2")
    def test_keeps_the_pipeline_state_in_the_lake(self, tmp_path):
        # When
        result = run_script(tmp_path, str(tmp_path / "lake"))

        # Then
        assert result.returncode == 0, result.stderr
        assert (tmp_path / "lake" / "pipelines" / "dozou_money_forward").is_dir()
        assert not (tmp_path / "home" / ".dlt" / "pipelines").exists()

    @pytest.mark.criterion("fixture-bronze-loader", "3")
    def test_ignores_the_dlt_settings_of_the_working_directory(self, tmp_path):
        # Given
        settings = tmp_path / "cwd" / ".dlt"
        settings.mkdir(parents=True)
        (settings / "secrets.toml").write_text("this is [ not toml\n")

        # When
        result = run_script(tmp_path, str(tmp_path / "lake"))

        # Then
        assert result.returncode == 0, result.stderr
        assert len(bronze_rows(connect_lake(tmp_path / "lake"))["transactions"]) > 0

    def test_loads_every_todoist_table(self, tmp_path):
        # When
        result = run_script(tmp_path, str(tmp_path / "lake"))

        # Then
        assert result.returncode == 0, result.stderr
        with connect_lake(tmp_path / "lake") as con:
            counts = {
                table: con.sql(f"SELECT count(*) FROM dozou.brz_todoist.{table}").fetchone()[0]
                for table in TODOIST_COLUMNS
            }
        assert all(counts.values()), counts

    def test_fails_with_usage_when_the_lake_dir_is_missing(self, tmp_path):
        # When
        result = run_script(tmp_path)

        # Then
        assert result.returncode == 2
        assert result.stderr.startswith("usage:")
        assert list((tmp_path / "cwd").iterdir()) == []
