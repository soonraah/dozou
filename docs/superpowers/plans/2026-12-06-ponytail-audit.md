# ponytail audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/ponytail-audit` の指摘のうち、本人が選んだ 1、2、3、6、7 を直す。

**Architecture:** 振る舞いを変えるのは 1 (空の `ID` を parse で弾く) だけである。2 は使い捨ての lake を作る shell の関数を 1 つの file に移して、2 つの script から `source` する。3、6、7 は削るだけである。

**Tech Stack:** Python 3.12 (dlt)、bash、dbt-duckdb、pytest。

**Spec:** `docs/superpowers/specs/2026-12-06-ponytail-audit-design.md`

## Global Constraints

- test、pre-commit の check、過去の spec の完了基準を緩めたり削ったりしない。`init.sh` と `tests/` を変えるのは 2 と 3 の範囲だけで、これは本人が了承している (2026-12-06)。
- 4 (`sqlfluff`) と 5 (ATTACH の helper) には触らない。
- pytest の test は `.claude/rules/pytest.md` に従う。新しい test には `@pytest.mark.criterion("ponytail-audit", "<番号>")` を付ける。
- agent が使う lake は、必ず `tmp/` か scratchpad の下に置く。

## Review Focus

- `dbt_yaml.sh apply` は、変更の前と同じように動かなければならない。Task 2 では、差分のない tree で `apply` を実行し、`git status` が clean のままであることを確かめる。
- 関数の中で張った `trap` は、shell 全体で効かなければならない。bash では関数の中の `trap` も global になる。Task 2 の lake が残らないことの確認 (成功時と失敗時) で確かめる。
- `init.sh` は相対 path、`dbt_yaml.sh` は絶対 path で `--project-dir` を渡している (dbt-osmosis の不具合を避けるため)。共通の関数は、引数を呼ぶ側から受け取り、path を自分で組み立てない。
- `*-paths` を削っても、dbt が見る node は変わってはならない。Task 4 で、変更の前後の `dbt ls` の出力が同じであることを確かめる。
- 空白だけの `ID` (`" "`) は、spec の「空」に入らないので弾かない。理由は、MoneyForward の export がそのような値を出す例がないためである。弾く範囲は広げない。

---

### Task 1: 空の ID を弾き、`classify_file` の別名を削る (指摘 1、7)

**Files:**

- Modify: `ingestion/money_forward.py` (`TRANSACTION_COLUMNS`、`classify_file`、`_column_hints`)
- Test: `tests/ingestion/test_money_forward_parse.py` (`TestParseFiles`)

**Interfaces:**

- Produces: `_parse_id(value: str) -> str` を作る。空の文字列なら `ValueError("empty")` を出す。

- [ ] **Step 1: failing test を書く**

`TestParseFiles` の criterion の test 群の先頭に置く。この class には今 criterion の test がないので、class の先頭になる。

```python
@pytest.mark.criterion("ponytail-audit", "2")
def test_names_the_file_and_line_when_an_id_is_empty(self):
    # Given
    files = [(JAN, edit(JAN, '"fixtureJan0000000000000000000000000000000001"', '""'))]

    # When / Then
    with pytest.raises(MoneyForwardFormatError, match=re.escape(f"{JAN}: line 2: column ID: empty")):
        parse_files(files)
```

`import re` を足す。

- [ ] **Step 2: 失敗を確かめる**

Run: `uv run --frozen pytest tests/ingestion/test_money_forward_parse.py -k id_is_empty -q`
Expected: FAIL (`DID NOT RAISE`)

- [ ] **Step 3: 実装する**

`_parse_id` を `_parse_text` の隣に置き、`TRANSACTION_COLUMNS` の `ID` の converter にする。`_column_hints` の `types` に `_parse_id: "text"` を足す。`classify_file` の `name = file_name` を削り、`file_name` をそのまま使う。

- [ ] **Step 4: 通ることを確かめる**

Run: `uv run --frozen pytest tests/ingestion -q`
Expected: すべて PASS。

- [ ] **Step 5: commit する**

```bash
git add ingestion/money_forward.py tests/ingestion/test_money_forward_parse.py
git commit -m "fix: reject an empty transaction ID while parsing"
```

### Task 2: 使い捨ての lake の処理を 1 つにまとめる (指摘 2)

**Files:**

- Create: `transformation/scripts/throwaway_lake.sh`
- Modify: `init.sh` (step 6)、`transformation/scripts/dbt_yaml.sh`

**Interfaces:**

- Produces (どちらも `source` してから呼ぶ):
  - `throwaway_lake_create <prefix>`: `mkdir -p tmp` を実行し、`lake="$(mktemp -d "$PWD/tmp/<prefix>.XXXXXX")"` で lake を作り、今の 4 つの `trap` (EXIT で `rm -rf "$lake"`、HUP 129、INT 130、TERM 143) を張り、`DOZOU_LAKE_DIR` を export する。`lake` は global の変数として残す。
  - `throwaway_lake_build <dbt の引数...>`: `uv run --frozen python tests/transformation/load_fixture_bronze.py "$lake"` を実行し、続けて `uv run --frozen dbt run --empty "$@"` を実行する。
- file の先頭の comment には、今の 2 か所の comment (signal の trap がある理由) を 1 つにまとめて移す。この file は実行せず、`source` するだけである。

- [ ] **Step 1: 変更の前の基準を取る**

Run: `bash transformation/scripts/dbt_yaml.sh check; echo $?`
Expected: `0`

- [ ] **Step 2: `throwaway_lake.sh` を作り、2 つの script をそれに置き換える**

- `init.sh`: `source transformation/scripts/throwaway_lake.sh` → `throwaway_lake_create dbt-unit-lake` → `throwaway_lake_build "${dbt_args[@]}"` → `dbt test --select test_type:unit`。
- `dbt_yaml.sh`: `throwaway_lake_create dbt-yaml-lake` → `DBT_TARGET_PATH` と `DBT_LOG_PATH` を `$lake` の下に export → `throwaway_lake_build "${dbt_args[@]}"`。check と apply の分岐は今のままにする。

- [ ] **Step 3: 成功したときに lake が残らないことを確かめる**

Run: `bash init.sh; echo $?; bash transformation/scripts/dbt_yaml.sh check; echo $?; ls tmp | grep -c lake`
Expected: `0`、`0`、`0`

- [ ] **Step 4: 失敗したときに lake が残らないことを確かめる**

`money_forward__transactions.sql` に `1 as probe_column` を足し、`bash transformation/scripts/dbt_yaml.sh check` を実行する (exit 1 になる)。
次に `_sample__unit_tests.yml` の expect の 2 行目を `"example 3"` に変え、`bash init.sh` を実行する (exit 1 になる)。
どちらの後も `ls tmp | grep -c lake` = `0` を確かめ、変更を戻す。

- [ ] **Step 5: `apply` が何も書き換えないことを確かめる**

Run: `bash transformation/scripts/dbt_yaml.sh apply; echo $?; git status --short`
Expected: `0`。`git status` には、この task で変えた 3 つの file しか出ない。

- [ ] **Step 6: commit する**

```bash
git add transformation/scripts/throwaway_lake.sh init.sh transformation/scripts/dbt_yaml.sh
git commit -m "refactor: share the throwaway lake setup of init.sh and dbt_yaml.sh"
```

### Task 3: `load_bronze` を削る (指摘 3)

**Files:**

- Modify: `tests/transformation/dbt_helpers.py`、`tests/transformation/test_money_forward_silver_build.py`、`tests/transformation/test_load_fixture_bronze_script.py`

**Interfaces:**

- Consumes: `tests.transformation.load_fixture_bronze.load_fixture_bronze(lake_dir: Path, work_dir: Path) -> None`

- [ ] **Step 1: 置き換える**

`dbt_helpers.load_bronze` と、そこでしか使っていない `load_fixture_bronze` の import を削る。
2 つの test file は `from tests.transformation.load_fixture_bronze import load_fixture_bronze` で import し、`load_bronze(` を `load_fixture_bronze(` に変える。

- [ ] **Step 2: 確かめる**

Run: `uv run --frozen pytest tests/transformation -q; grep -rn "load_bronze\b" tests; git diff main --stat -- tests/transformation`
Expected: すべて PASS、grep は何も出さない。diff の中身は、import と呼ぶ関数の名前だけである。

- [ ] **Step 3: commit する**

```bash
git add tests/transformation
git commit -m "refactor: call load_fixture_bronze directly in the dbt tests"
```

### Task 4: `dbt init` の残りを削る (指摘 6)

**Files:**

- Modify: `transformation/dbt_project.yml`
- Delete: `transformation/{analyses,seeds,snapshots,tests}/.gitkeep`

- [ ] **Step 1: 変更の前の node の一覧を取る**

Run: `DOZOU_LAKE_DIR=$PWD/tmp/ls-lake uv run --frozen dbt ls --project-dir transformation --profiles-dir transformation --quiet > /private/tmp/claude-501/s/665760674488/scratchpad/ls-before.txt`
(`dbt ls` は lake に接続しない。)

- [ ] **Step 2: 削る**

`dbt_project.yml` の先頭の、`dbt init` が生成した comment と、`model-paths` から `snapshot-paths` までの 6 行を削る。`clean-targets` と、このプロジェクトが書いた comment (`flags` 以降) は残す。
4 つの `.gitkeep` を `git rm` する。

- [ ] **Step 3: 確かめる**

同じ `dbt ls` を `ls-after.txt` に書き出し、`diff` が空であることを確かめる。`rm -rf tmp/ls-lake` で片付ける。
Run: `uv run --frozen pytest tests/transformation -q`
Expected: すべて PASS。

- [ ] **Step 4: commit する**

```bash
git add -A transformation
git commit -m "chore: drop the dbt init leftovers"
```

### Task 5: review と記録

- [ ] **Step 1:** branch 全体を superpowers の reviewer と `/ponytail-review` で review し、指摘を AGENTS.md の規則に従って扱う。
- [ ] **Step 2:** `bash init.sh` が exit 0 で終わることを確かめる (完了基準 1)。
- [ ] **Step 3:** `claude-progress.md` に session の entry を書く。audit の結果の要約、4 を残す理由 (本人の判断。使う予定がある)、5 を見送る理由 (別の directory の helper の共有は、pytest の rules が決めていない)、review の指摘を含める (完了基準 7)。
- [ ] **Step 4:** `feature_list.json` の `ponytail-audit` に完了基準ごとの evidence と `testedAt` を書き、`status` を `pass` にする。commit し、push して PR を作る。
