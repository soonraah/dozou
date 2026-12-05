"""Tests for find_missing_descriptions, which reports the empty descriptions in dbt's manifest."""

import pytest

from transformation.scripts.check_descriptions import find_missing_descriptions


def model(name: str, description: str, columns: dict[str, str], package: str = "dozou") -> dict:
    """A model node of the manifest, with its columns in the given order."""
    return {
        "unique_id": f"model.{package}.{name}",
        "resource_type": "model",
        "package_name": package,
        "name": name,
        "description": description,
        "columns": {col: {"name": col, "description": desc} for col, desc in columns.items()},
    }


def manifest(*models: dict) -> dict:
    """A manifest with the given models and a data test node, which has no description to check."""
    data_test = {
        "unique_id": "test.dozou.unique_a__x_id",
        "resource_type": "test",
        "package_name": "dozou",
        "name": "unique_a__x_id",
        "description": "",
        "columns": {},
    }
    return {"nodes": {node["unique_id"]: node for node in (*models, data_test)}}


class TestFindMissingDescriptions:
    def test_returns_nothing_when_every_description_is_written(self):
        # When / Then
        assert find_missing_descriptions(manifest(model("a__x", "説明", {"id": "ID"}))) == []

    @pytest.mark.parametrize(
        ("models", "expected"),
        [
            # the column description is empty
            ([model("a__x", "説明", {"id": "ID", "label": ""})], ["a__x.label"]),
            # the column description is only whitespace
            ([model("a__x", "説明", {"id": " \n"})], ["a__x.id"]),
            # only the model description is empty
            ([model("a__x", "", {"id": "ID"})], ["a__x"]),
            # several models, reported in model name order
            ([model("b__y", "説明", {"v": ""}), model("a__x", "", {"id": ""})], ["a__x", "a__x.id", "b__y.v"]),
        ],
    )
    def test_reports_each_missing_description(self, models, expected):
        # When / Then
        assert find_missing_descriptions(manifest(*models)) == expected

    def test_ignores_models_of_other_packages(self):
        # When / Then
        assert find_missing_descriptions(manifest(model("pkg__x", "", {"id": ""}, package="other"))) == []
