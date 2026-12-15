"""Load the fictional MoneyForward and Todoist fixtures into the bronze layer of a throwaway lake.

The silver models read bronze through source(), so a lake without it cannot be built.
This is the only code that loads the fixture bronze: init.sh (step 6) and README.md run
it as a script from the repo root, and the dbt tests call load_fixture_bronze().

Usage::

    uv run python tests/transformation/load_fixture_bronze.py <lake_dir>

Run as a script, it works in <lake_dir> so that dlt does not read the repo's .dlt/
(dlt looks for .dlt/ in the working directory), and it turns dlt's telemetry off as
the repo's .dlt/config.toml would. dlt's pipeline state goes to <lake_dir>/pipelines.
See docs/superpowers/specs/2026-12-05-fixture-bronze-loader-design.md.
"""

import os
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCES = ("money_forward", "todoist")


def load_fixture_bronze(lake_dir: Path, work_dir: Path, sources: tuple[str, ...] = SOURCES) -> None:
    """Load the fixtures of the given sources into the bronze layer of the lake in lake_dir.

    The inbox, the raw files and dlt's pipeline state go under work_dir, never the shared ~/.dlt/.
    A test that builds one source's models loads only that source, which keeps it fast.
    """
    unknown = set(sources) - set(SOURCES)
    if unknown:
        raise ValueError(f"unknown source: {', '.join(sorted(unknown))}")

    # Imported here, not at the top: main() must move the working directory before
    # dlt first reads its settings.
    from ingestion import todoist
    from ingestion.money_forward import run
    from tests.ingestion.money_forward_helpers import FIXTURES
    from tests.ingestion.todoist_helpers import DAY, NEXT_DAY, write_raw

    if "money_forward" in sources:
        inbox = work_dir / "inbox"
        # A lake left by a killed run may already hold the inbox.
        shutil.copytree(FIXTURES, inbox, dirs_exist_ok=True)
        run(inbox.as_uri(), lake_dir, work_dir / "pipelines")

    if "todoist" in sources:
        raw_dir = work_dir / "raw"
        write_raw(raw_dir, "events", DAY)
        write_raw(raw_dir, "snapshots", NEXT_DAY)
        todoist.load([DAY], raw_dir, lake_dir)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {argv[0]} <lake_dir>", file=sys.stderr)
        return 2
    lake_dir = Path(argv[1]).resolve()
    lake_dir.mkdir(parents=True, exist_ok=True)
    os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"
    # DLT_PROJECT_DIR would make dlt read the .dlt/ there instead of the working directory's.
    os.environ.pop("DLT_PROJECT_DIR", None)
    os.chdir(lake_dir)
    # Run by its path, Python puts only this file's directory on sys.path.
    sys.path.insert(0, str(REPO_ROOT))
    load_fixture_bronze(lake_dir, lake_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
