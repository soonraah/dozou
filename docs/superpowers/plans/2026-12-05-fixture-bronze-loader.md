# fixture bronze loader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使い捨ての lake に fixture の bronze を取り込む code を `tests/transformation/load_fixture_bronze.py` の 1 か所にまとめ、script として実行したときは repo の `.dlt/` を読ませない。

**Architecture:** 関数 `load_fixture_bronze(lake_dir, work_dir)` が取り込みの唯一の code で、pytest の `load_bronze` はそれを呼ぶ。script の `main()` は telemetry を止め、作業 directory を lake に移し、repo の root を `sys.path` に足してから関数を呼ぶ。`init.sh` の step 6 と README の block は script を呼ぶ。

**Tech Stack:** Python 3.12、dlt 1.32.0、pytest、bash。

**Spec:** `docs/superpowers/specs/2026-12-05-fixture-bronze-loader-design.md`

## Global Constraints

- 既存の test file (`tests/**/test_*.py`) は変えない。`load_bronze(lake_dir: Path, work_dir: Path) -> None` の signature も変えない。
- 環境変数と作業 directory は script の process の中だけで変える。共有する関数の中では変えない。
- `ingestion` と fixture の import は `load_fixture_bronze` の中で行う (dlt が設定を読む前に作業 directory を移すため)。
- `init.sh` と README の block は、取り込みの行だけを置き換える。subshell、`trap`、`mktemp`、dbt の command は変えない。
- test は `.claude/rules/pytest.md` に従う。

## Review Focus

- 作業 directory に壊れた `.dlt/secrets.toml` があっても script は成功する。Task 1 の `test_ignores_the_dlt_settings_of_the_working_directory` で確かめる。
- 相対 path の `<lake_dir>` を渡しても、作業 directory を移す前に絶対 path にしているので、呼び出し元から見た場所に lake ができる。Task 1 の usage の test とは別に、`test_loads_the_fixtures_into_the_bronze_of_the_lake` で相対 path を渡す。
- 引数がないときは何も作らずに exit 2 で終わる。Task 1 の `test_fails_with_usage_when_the_lake_dir_is_missing`。
- `~/.dlt/pipelines/` に state を作らない。subprocess の `HOME` を `tmp_path` に向け、`<lake_dir>/pipelines/dozou_money_forward` があることを確かめる。
- script が失敗しても init.sh の `trap` で lake は消える (既存の挙動、Task 2 で `ls tmp` を確かめる)。

---

### Task 1: script と `load_bronze` の付け替え

**Files:**

- Create: `tests/transformation/load_fixture_bronze.py`
- Modify: `tests/transformation/dbt_helpers.py` (`load_bronze` の中身、不要になる import)
- Test: `tests/transformation/test_load_fixture_bronze_script.py`

**Interfaces:**

- Produces: `load_fixture_bronze(lake_dir: Path, work_dir: Path) -> None`、`main(argv: list[str]) -> int`、`SCRIPT = Path(__file__)` 相当の path を test が使う。

- [ ] **Step 1: test を書く** (class `TestScript`、subprocess は `sys.executable <script> <args>`、`cwd` は `tmp_path / "cwd"`、env は `os.environ` に `HOME=tmp_path/"home"` を上書きし `DOZOU_LAKE_DIR` を除く)
  - `test_loads_the_fixtures_into_the_bronze_of_the_lake` (criterion 2): 相対 path `lake` を渡し、exit 0。`bronze_rows(connect_lake(cwd/"lake"))` が、`load_bronze(tmp_path/"expected", tmp_path/"work")` の lake の `bronze_rows` と等しい。
  - `test_keeps_the_pipeline_state_in_the_lake` (criterion 2): `<lake>/pipelines/dozou_money_forward` が directory。`tmp_path/"home"/".dlt"` がない。
  - `test_ignores_the_dlt_settings_of_the_working_directory` (criterion 3): `cwd/.dlt/secrets.toml` に `this is [ not toml` を書く。exit 0、bronze の transactions が 0 行より多い。
  - `test_fails_with_usage_when_the_lake_dir_is_missing`: 引数なしで exit 2、stderr に `usage:`、cwd に何も作られない。
- [ ] **Step 2: 実行して失敗を確かめる** — `uv run --frozen pytest tests/transformation/test_load_fixture_bronze_script.py -q` → script がないので 4 failed。
- [ ] **Step 3: script を実装する** — `load_fixture_bronze` は今の `load_bronze` の中身。`main` は引数の数を確かめ、`lake_dir = Path(argv[1]).resolve()` を作り、`RUNTIME__DLTHUB_TELEMETRY=false`、`os.chdir(lake_dir)`、`sys.path.insert(0, repo root)` の後に `load_fixture_bronze(lake_dir, lake_dir)`。
- [ ] **Step 4: `load_bronze` を `load_fixture_bronze` に任せる** — `from tests.transformation.load_fixture_bronze import load_fixture_bronze`。
- [ ] **Step 5: 実行して通ることを確かめる** — `uv run --frozen pytest tests/transformation -q` → 全 pass。
- [ ] **Step 6: commit**

### Task 2: init.sh と README

**Files:**

- Modify: `init.sh` (step 6 の `python -c` の行)、`README.md` (`### unit test` の block の `python -c` の行と、その前の説明)

- [ ] **Step 1: 置き換える** — init.sh: `uv run --frozen python tests/transformation/load_fixture_bronze.py "$dbt_lake"`。README: `uv run python tests/transformation/load_fixture_bronze.py "$DOZOU_LAKE_DIR" &&`。
- [ ] **Step 2: `bash init.sh`** → exit 0、`PASS=2`、`ls tmp | grep -c dbt-unit-lake` = 0。
- [ ] **Step 3: README の block をそのまま実行** → unit test PASS、lake なし、`echo "${DOZOU_LAKE_DIR:-}"` が空。
- [ ] **Step 4: 重複がないことを確かめる** — `grep -rn "money_forward import run" init.sh README.md tests` が `load_fixture_bronze.py` だけ。`git diff main --stat -- 'tests/**/test_*.py'` が新しい file だけ。
- [ ] **Step 5: commit**
