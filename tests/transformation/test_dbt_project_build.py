"""Running the dbt project in transformation/ against a DuckLake in tmp_path."""

import pytest
from dbt_helpers import PROJECT_DIR


class TestDbtProject:
    @pytest.mark.criterion("dbt-project", "2.1")
    def test_passes_debug(self, dbt_env):
        # When
        result = dbt_env.dbt("debug")

        # Then
        assert result.success

    def test_fails_when_the_lake_dir_is_missing(self, dbt_env, monkeypatch):
        # Given
        missing = dbt_env.lake_dir / "missing"
        monkeypatch.setenv("DOZOU_LAKE_DIR", str(missing))

        # When
        result = dbt_env.dbt("debug")

        # Then
        assert not result.success
        assert not missing.exists()

    def test_writes_nothing_under_the_project_dir(self, dbt_env):
        # Given
        before = sorted(PROJECT_DIR.rglob("*"))

        # When
        dbt_env.dbt("debug")

        # Then
        assert sorted(PROJECT_DIR.rglob("*")) == before
