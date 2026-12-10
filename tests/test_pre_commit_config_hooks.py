"""pre-commit の設定 (.pre-commit-config.yaml) の hook の振る舞いを test する。"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def run_hook(repo: Path, hook_id: str, path: str) -> subprocess.CompletedProcess:
    """Run one hook of the repo's config on one new file in a fresh git repo."""
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    shutil.copy(REPO_ROOT / ".pre-commit-config.yaml", repo)
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("a,b\n")
    return subprocess.run(
        [sys.executable, "-m", "pre_commit", "run", hook_id, "--files", path],
        cwd=repo,
        # Keeps pre-commit's own store under the test's directory.
        env={**os.environ, "PRE_COMMIT_HOME": str(repo / ".pre-commit-home")},
        capture_output=True,
        text=True,
    )


class TestRejectDataCsv:
    @pytest.mark.criterion("secret-scan", "1")
    @pytest.mark.parametrize(
        "path",
        [
            "data.csv",  # repo の root
            "ingestion/data.csv",  # 下の階層
            "export.CSV",  # 拡張子が大文字
            "収入・支出詳細_2026-01-01_2026-01-31 (1).csv",  # 日本語と空白、browser の名前の揺れ
            "tests/ingestion/fixtures/data.csv",  # tests/fixtures/ ではない fixtures
        ],
    )
    def test_rejects_a_csv_when_it_is_outside_the_fixtures(self, tmp_path, path):
        # When
        result = run_hook(tmp_path, "reject-data-csv", path)

        # Then
        assert result.returncode == 1
        assert "tests/fixtures/" in result.stdout

    @pytest.mark.criterion("secret-scan", "1")
    def test_passes_a_csv_when_it_is_under_the_fixtures(self, tmp_path):
        # When
        result = run_hook(tmp_path, "reject-data-csv", "tests/fixtures/money_forward/data.csv")

        # Then
        assert result.returncode == 0

    def test_passes_a_file_when_it_is_not_a_csv(self, tmp_path):
        # When
        result = run_hook(tmp_path, "reject-data-csv", "README.md")

        # Then
        assert result.returncode == 0
