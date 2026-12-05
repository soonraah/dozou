"""Report the models and columns of the dozou dbt project whose description is empty.

The silver and gold YAML is a data dictionary, so every model and column needs a description.
The project has no bronze models (bronze is a source), so every model of the project is checked.
This reads only the columns the YAML lists: that the YAML lists every column of the model is
what dbt-osmosis checks. transformation/scripts/dbt_yaml.sh runs both.

Usage::

    uv run python transformation/scripts/check_descriptions.py <target>/manifest.json

See docs/superpowers/specs/2026-12-06-dbt-osmosis-design.md.
"""

import json
import sys
from pathlib import Path

PROJECT = "dozou"


def find_missing_descriptions(manifest: dict) -> list[str]:
    """Return "<model>" and "<model>.<column>" for each empty description, by model name."""
    models = sorted(
        (
            node
            for node in manifest["nodes"].values()
            if node["resource_type"] == "model" and node["package_name"] == PROJECT
        ),
        key=lambda node: node["name"],
    )
    missing = []
    for node in models:
        if not node["description"].strip():
            missing.append(node["name"])
        for column in node["columns"].values():
            if not column["description"].strip():
                missing.append(f"{node['name']}.{column['name']}")
    return missing


def main(argv: list[str]) -> int:
    manifest = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    missing = find_missing_descriptions(manifest)
    for name in missing:
        print(f"missing description: {name}", file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
