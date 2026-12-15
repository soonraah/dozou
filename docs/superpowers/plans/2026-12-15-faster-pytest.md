# Faster pytest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** init.sh の pytest を、並列化と build の範囲の絞り込みで速くする。

**Architecture:** pytest-xdist で init.sh の pytest を `-n auto` で実行する。`load_fixture_bronze` に `sources` を足し、build の test は必要な source だけを取り込んで、必要な model だけを build する。

**Tech Stack:** pytest、pytest-xdist、dlt、dbt-duckdb、uv

**Spec:** `docs/superpowers/specs/2026-12-15-faster-pytest-design.md`

## Global Constraints

- test の件数と assert は変えない。変えるのは `load_fixture_bronze` の引数と `dbt build` の `--select` だけ。
- 並列で落ちる test は原因を直す。並列から外したり飛ばしたりしない。
- `.claude/rules/pytest.md` に従う (class、Given / When / Then、function scope の `tmp_path`)。
- `-n auto` は `addopts` ではなく init.sh に書く。

## Review Focus

- script として呼ぶ `load_fixture_bronze.py` (throwaway_lake.sh) は両方の source を取り込み続ける: 既存の `test_load_fixture_bronze_script.py` が確かめる。
- `sources` に未知の名前: 黙って何も取り込まないのは誤りの元なので `ValueError` にする (Task 1 の test)。
- 並列の worker が DuckDB の extension の install で競合しない: Task 3 の init.sh の実行で確かめる。

---

### Task 1: `load_fixture_bronze` の `sources`

**Files:**

- Modify: `tests/transformation/load_fixture_bronze.py`
- Test: `tests/transformation/test_load_fixture_bronze_sources.py` (新規)

**Interfaces:**

- Produces: `load_fixture_bronze(lake_dir: Path, work_dir: Path, sources: tuple[str, ...] = ("money_forward", "todoist")) -> None`

- [ ] **Step 1: test を書く。** class `TestLoadFixtureBronze`、`monkeypatch.chdir(tmp_path)` の後に呼び、`information_schema.tables` の `table_schema` の集合を見る。
  - `test_loads_only_the_given_sources` (criterion `faster-pytest` `2`): `("money_forward",)` で `{"brz_money_forward"}` を含み、`brz_todoist` を含まない。
  - `test_loads_every_source_by_default` (criterion `faster-pytest` `2`): 両方を含む。
  - `test_rejects_an_unknown_source`: `pytest.raises(ValueError, match="unknown source")`、lake に何もできない。
- [ ] **Step 2: 失敗を確かめる。** `uv run pytest tests/transformation/test_load_fixture_bronze_sources.py -v` → `sources` がなく FAIL。
- [ ] **Step 3: 実装する。** 未知の名前を先に検査し、`"money_forward" in sources` と `"todoist" in sources` で分岐する。
- [ ] **Step 4: 通ることを確かめる。** 同じ command と `tests/transformation/test_load_fixture_bronze_script.py` が PASS。
- [ ] **Step 5: commit。** `perf: let the fixture bronze loader load chosen sources`

### Task 2: build の test を絞る

**Files:**

- Modify: `tests/transformation/test_money_forward_silver_build.py`、`test_finance_gold_build.py`、`test_todoist_silver_build.py`

- [ ] **Step 1: 書き換える。** spec の表のとおり。
  - MF silver: `load_fixture_bronze(..., sources=("money_forward",))`、`dbt_env.dbt("build", "--select", "silver.money_forward")`。
  - finance gold: `sources=("money_forward",)`、`dbt_env.dbt("build", "--select", "silver.money_forward", "gold.finance")`。
  - Todoist silver: `sources=("todoist",)` (select は今のまま)。
  - 同じ引数が file の中で繰り返すので、各 file の先頭に定数 (`SOURCES`、`SELECT`) を置く。
- [ ] **Step 2: 確かめる。** `uv run pytest tests/transformation -v` が全件 PASS、件数が変更前と同じ (Task 1 の 3 件を除く)。
- [ ] **Step 3: commit。** `perf: build only the models each dbt test checks`

### Task 3: 並列化

**Files:**

- Modify: `pyproject.toml`、`uv.lock`、`init.sh`

- [ ] **Step 1:** `uv add --dev pytest-xdist`。
- [ ] **Step 2:** init.sh の step 5 を `uv run --frozen pytest -n auto` にし、理由の comment を 1 行書く。
- [ ] **Step 3: 確かめる。** `time bash init.sh` が exit 0、step 5 が全件 PASS、skip なし。
- [ ] **Step 4: commit。** `perf: run pytest in parallel in init.sh`

### Task 4: 計測と記録

- [ ] 変更前 (main の時点の init.sh) と変更後の init.sh 全体と step 5 の時間を `claude-progress.md` に書き、`feature_list.json` の evidence を埋める。
