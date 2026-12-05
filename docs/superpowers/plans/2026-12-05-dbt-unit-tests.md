# dbt unit tests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** gold の sample model に dbt の unit test を 1 つ置き、`bash init.sh` の step 6 で使い捨ての lake に対して実行する。

**Architecture:** unit test は `models/<層>/<domain>/_<domain>__unit_tests.yml` に置く。`init.sh` は `tmp/` の下に `mktemp -d` で lake を作り、`dbt run --empty` で親を 0 行で作ってから `dbt test --select test_type:unit` を実行し、`trap` で lake を消す。

**Tech Stack:** dbt-core 1.12.7、dbt-duckdb 1.11.1 (DuckLake)、bash。

**Spec:** `docs/superpowers/specs/2026-12-05-dbt-unit-tests-design.md`

## Global Constraints

- unit test の名前は `<model>__<振る舞い>`。振る舞いは model を主語にした三人称単数の動詞句。
- `given` と `expect` は inline の `dict` 形式で、要る列だけを書く。
- model の SQL と `_sample__models.yml` は変えない。
- `init.sh` は実データの lake (`~/.local/share/dozou/`) を開かない。終了後に step 6 の lake を残さない。
- dbt は repo の root から `--project-dir transformation --profiles-dir transformation` を付けて実行する。

## Review Focus

- step 6 の dbt が失敗したとき (`set -e` で抜けたとき) も、`trap` で lake が消える。Task 1 の Step 5 で確かめる。
- 呼び出す側の shell に `DOZOU_LAKE_DIR` が設定されていても、step 6 は使い捨ての lake を使う。step 6 の中で必ず上書きする。
- `tmp/` がない clone でも step 6 が動く (`mkdir -p tmp`)。
- step 6 の `DOZOU_LAKE_DIR` が step 5 (pytest) などほかの step に漏れない。step 6 は最後の step なので、`export` は step 6 の中でだけ行う。
- unit test が 0 件になると、`dbt test` は exit 0 のまま `PASS` が出ない。完了基準 1 で、出力に `PASS=1` があることを確かめる。

---

### Task 1: unit test と init.sh の step 6

**Files:**

- Create: `transformation/models/gold/sample/_sample__unit_tests.yml`
- Modify: `init.sh` (step の表示を `[n/6]` にし、step 5 と最後の echo の間に step 6 を足す)

**Interfaces:**

- Produces: unit test `sample__fct_examples__keeps_every_example`。

- [ ] **Step 1: init.sh に step 6 を足す**

`step()` の表示を `[%s/6]` にする。step 6 の名前は `dbt unit tests`。中身:

```bash
step 6 "dbt unit tests"
# Unit tests need the parent models in a lake: build them with 0 rows in a throwaway lake.
mkdir -p tmp
dbt_lake="$(mktemp -d "$PWD/tmp/dbt-unit-lake.XXXXXX")"
trap 'rm -rf "$dbt_lake"' EXIT
export DOZOU_LAKE_DIR="$dbt_lake"
dbt_args=(--project-dir transformation --profiles-dir transformation)
uv run --frozen dbt run --empty "${dbt_args[@]}"
uv run --frozen dbt test --select test_type:unit "${dbt_args[@]}"
```

- [ ] **Step 2: unit test がない状態で実行し、PASS がないことを確かめる**

Run: `bash init.sh 2>&1 | tail -5`
Expected: exit 0 で、step 6 に `Nothing to do` などが出て `PASS=1` がない (完了基準 1 の確認が意味を持つことの確認)。

- [ ] **Step 3: unit test を書く**

`_sample__unit_tests.yml` に `version: 2` と `unit_tests:` を書く。test は 1 つ:

- `name: sample__fct_examples__keeps_every_example`、`model: sample__fct_examples`、`description` は「gold の table が silver の行を、列を変えずにすべて持つ」旨。
- `given`: `input: ref('sample__examples')`、2 行 (`{example_id: 1, label: "example 1"}`、`{example_id: 2, label: "example 2"}`)。
- `expect`: 同じ 2 行。

- [ ] **Step 4: 実行して通ることを確かめる (完了基準 1、2)**

Run: `bash init.sh; echo "exit=$?"`
Expected: `exit=0`。step 6 の出力に `PASS sample__fct_examples::sample__fct_examples__keeps_every_example` と `PASS=1` がある。

- [ ] **Step 5: 期待値を壊して失敗することと、lake が消えることを確かめる (完了基準 3、4)**

`expect` の 2 行目の `label` を `"example 3"` にして `bash init.sh; echo "exit=$?"` を実行する。
Expected: `exit=` が 0 以外、出力に `FAIL 1` (unit test の FAIL)。
その後 `ls tmp | grep dbt-unit-lake` が何も出さない。元に戻して `git diff transformation/` が空になることを確かめる。

- [ ] **Step 6: 成功時にも lake が消えることを確かめる (完了基準 4)**

Run: `bash init.sh >/dev/null && ls tmp | grep -c dbt-unit-lake`
Expected: `0`。

- [ ] **Step 7: Commit**

```bash
git add init.sh transformation/models/gold/sample/_sample__unit_tests.yml
git commit -m "test(transformation): add a sample dbt unit test and run unit tests in init.sh"
```

### Task 2: README と記録

**Files:**

- Modify: `README.md` (`## dbt` の節)
- Modify: `feature_list.json`、`claude-progress.md`

- [ ] **Step 1: README の dbt の節に unit test の項を足す**

書くこと: unit test は `models/<層>/<domain>/_<domain>__unit_tests.yml` に置く、名前は `<model>__<振る舞い>`、`bash init.sh` の step 6 が使い捨ての lake で実行する、単独で実行する command (`DOZOU_LAKE_DIR` を `tmp/` の下に向けて `dbt run --empty` と `dbt test --select test_type:unit`)。実データの lake では実行しない旨。

- [ ] **Step 2: pre-commit を通す**

Run: `bash init.sh; echo "exit=$?"`
Expected: `exit=0` (pymarkdown が README を通す)。

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: describe where dbt unit tests live and how to run them"
```

- [ ] **Step 4: feature_list.json と claude-progress.md を更新して commit する**

`dbt-unit-tests` の `evidence` に完了基準 1〜5 の command と結果、`testedAt`、`status: pass`。progress の entry を AGENTS.md の書式で追記する。
