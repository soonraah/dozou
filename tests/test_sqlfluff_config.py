"""SQLFluff の設定 (.sqlfluff) が公式の dbt templater を選ぶことを test する。"""

from pathlib import Path

import pytest
from sqlfluff.core import FluffConfig

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestSqlfluffConfig:
    @pytest.mark.criterion("sqlfluff", "7")
    def test_selects_the_official_dbt_templater(self):
        # Given
        config = FluffConfig.from_path(str(REPO_ROOT))

        # When
        templater_class = config.get_templater_class()

        # Then
        # dbt-core-interface (a dependency of dbt-osmosis) also registers a templater named dbt.
        assert templater_class.__module__ == "sqlfluff_templater_dbt.templater"
