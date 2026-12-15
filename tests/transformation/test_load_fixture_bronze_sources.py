"""Choosing which fixture sources load_fixture_bronze() loads into the bronze of the lake."""

import pytest
from dbt_helpers import connect_lake

from tests.transformation.load_fixture_bronze import load_fixture_bronze


def schemas(lake_dir) -> set[str]:
    """Schemas that hold a table in the lake in lake_dir."""
    with connect_lake(lake_dir) as con:
        rows = con.sql("SELECT DISTINCT table_schema FROM information_schema.tables WHERE table_catalog = 'dozou'")
        return {schema for (schema,) in rows.fetchall()}


class TestLoadFixtureBronze:
    @pytest.mark.criterion("faster-pytest", "2")
    def test_loads_only_the_given_sources(self, tmp_path, monkeypatch):
        # Given
        monkeypatch.chdir(tmp_path)
        (tmp_path / "lake").mkdir()

        # When
        load_fixture_bronze(tmp_path / "lake", tmp_path / "work", sources=("money_forward",))

        # Then
        assert "brz_money_forward" in schemas(tmp_path / "lake")
        assert "brz_todoist" not in schemas(tmp_path / "lake")

    @pytest.mark.criterion("faster-pytest", "2")
    def test_loads_every_source_by_default(self, tmp_path, monkeypatch):
        # Given
        monkeypatch.chdir(tmp_path)
        (tmp_path / "lake").mkdir()

        # When
        load_fixture_bronze(tmp_path / "lake", tmp_path / "work")

        # Then
        assert {"brz_money_forward", "brz_todoist"} <= schemas(tmp_path / "lake")

    def test_rejects_an_unknown_source(self, tmp_path, monkeypatch):
        # Given
        monkeypatch.chdir(tmp_path)
        (tmp_path / "lake").mkdir()

        # When / Then
        with pytest.raises(ValueError, match="unknown source: zaim"):
            load_fixture_bronze(tmp_path / "lake", tmp_path / "work", sources=("money_forward", "zaim"))

        # Then
        assert list((tmp_path / "lake").iterdir()) == []
        assert not (tmp_path / "work").exists()
