# silver by source Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** silver の schema の単位を domain から source にし、MoneyForward の silver を `slv_finance` から `slv_money_forward` に移す。

**Architecture:** macro は `models/<layer>/<単位>/` から schema と table の名前を作るので、model の directory と名前を変えるだけで schema が変わる。test は名前だけを新しくし、規則の文書 (data-modeling.md、naming.md) と README を、silver = source、統合 = gold に書き直す。

**Tech Stack:** dbt-duckdb、DuckLake、pytest、Markdown。

**Spec:** `docs/superpowers/specs/2026-12-06-silver-by-source-design.md`

## Global Constraints

- model の SQL の select、column、materialization は変えない。場所と名前だけを変える。
- gold と platinum の単位は domain のまま。`models/silver/sample/` と `models/gold/sample/` は変えない。
- 過去の spec、plan、`claude-progress.md` の過去の entry、`feature_list.json` の過去の `evidence` は変えない。
- 既存の test は名前と期待値の名前だけを変え、何を確かめるかは変えない (spec の承認に含む)。
- macro の error message は `dozou naming rule:` で始まることを保つ。
- 文書は既存の文体 (常体、technical term は英語) に従う。
- 実データの lake (`~/.local/share/dozou/`) に agent は触れない。lake は `tmp/` か `tmp_path` の下だけ。
- test は `.claude/rules/pytest.md` に従う。

## Review Focus

- 名前の変わった model の古い view が lake に残る: 新しい lake では `slv_finance` が作られないこと。Task 1 の `test_writes_the_sample_models_with_the_naming_rules` の `schemas` の期待値で確かめる。
- README の `slv_finance` を消す SQL が DuckLake で動かない: Task 3 で `tmp/` の lake に旧 schema を作り、README の SQL を実行して確かめる。
- unit test の `name` を変え忘れて `finance__` が残る: Task 1 の grep で確かめる。
- macro の error message を変えて 2.6 の test が壊れる: Task 1 で `tests/transformation` 全体を実行する。
- `--select silver.money_forward` が何も選ばない (typo): Task 3 で `dbt ls --select silver.money_forward` が 2 model と data test を返すことを確かめる。

---

### Task 1: dbt の model と test を source の名前にする

**Files:**

- Move: `transformation/models/silver/finance/` → `transformation/models/silver/money_forward/`
  - `finance__transactions.sql` → `money_forward__transactions.sql`
  - `finance__asset_snapshots.sql` → `money_forward__asset_snapshots.sql`
  - `_finance__models.yml` → `_money_forward__models.yml` (model 名を `money_forward__...` に)
  - `_finance__unit_tests.yml` → `_money_forward__unit_tests.yml` (`name` を `money_forward__asset_snapshots__marks_the_latest_snapshot_of_each_month`、`model` を `money_forward__asset_snapshots` に)
- Modify: `transformation/macros/generate_schema_name.sql`、`transformation/macros/generate_alias_name.sql` (comment と error message の `<domain>` だけ)
- Move/Modify: `tests/transformation/test_finance_silver_build.py` → `tests/transformation/test_money_forward_silver_build.py`
- Modify: `tests/transformation/test_dbt_project_build.py` (2.2 だけ)

**Interfaces:**

- Produces: schema `slv_money_forward`、view `transactions`、`asset_snapshots`; dbt の selector `silver.money_forward`; model `money_forward__transactions`、`money_forward__asset_snapshots`。Task 3 が README で使う。

- [ ] **Step 1: test を新しい名前にする (失敗する test)**

`git mv tests/transformation/test_finance_silver_build.py tests/transformation/test_money_forward_silver_build.py` の後に次を変える。

- module docstring: `Building the MoneyForward silver models in transformation/ from the fixture bronze in tmp_path.`
- class `TestFinanceSilver` → `TestMoneyForwardSilver`
- `slv_finance` → `slv_money_forward` (`silver_rows` と各 test の SQL と `table_type` / `columns` の引数)
- `model.dozou.finance__` → `model.dozou.money_forward__`、期待する data test の名前を `not_null_money_forward__asset_snapshots_snapshot_date`、`not_null_money_forward__transactions_transaction_id`、`unique_money_forward__asset_snapshots_snapshot_date`、`unique_money_forward__transactions_transaction_id` に
- 2.1 の 2 つの test に `@pytest.mark.criterion("silver-by-source", "2")` を足す (mf-silver の marker は残す)

`test_dbt_project_build.py` の `test_writes_the_sample_models_with_the_naming_rules`:

- `table_schema IN ('gld_sample', 'slv_finance', 'slv_sample')` → `('gld_sample', 'slv_money_forward', 'slv_sample')`
- `assert schemas == ["gld_sample", "main", "slv_money_forward", "slv_sample"]` (`slv_finance` が作られないことも示す)
- `tables` の期待値の `slv_finance` 2 行を `("slv_money_forward", "asset_snapshots", "VIEW")`、`("slv_money_forward", "transactions", "VIEW")` に
- `@pytest.mark.criterion("silver-by-source", "2")` を足す

- [ ] **Step 2: 失敗を確かめる**

Run: `uv run --frozen pytest tests/transformation/test_money_forward_silver_build.py tests/transformation/test_dbt_project_build.py -q`
Expected: FAIL (`slv_money_forward` がない、data test の名前が違う)

- [ ] **Step 3: model を移す**

`git mv` で上の Files のとおり移し、YAML の model 名と unit test の `name` / `model` を変える。SQL は変えない。
macro の comment の例は `models/silver/money_forward/money_forward__transactions.sql -> transactions` にし、comment と error message の `<domain>` は `<unit>` (silver は source、gold 以降は domain) と分かる表現にする。

- [ ] **Step 4: 通ることを確かめる**

Run: `uv run --frozen pytest tests/transformation -q`
Expected: 全件 PASS (2.6 の naming rule の test を含む)

Run: `grep -rn "slv_finance\|finance__transactions\|finance__asset_snapshots\|silver/finance\|TestFinanceSilver" transformation tests init.sh`
Expected: 出力なし (`transformation/target/` などの生成物は除く)

- [ ] **Step 5: Commit**

```bash
git add -A transformation tests
git commit -m "refactor(transformation): move the MoneyForward silver models to slv_money_forward"
```

### Task 2: 規則の文書を silver = source、統合 = gold にする

**Files:**

- Modify: `docs/references/data-modeling.md`
- Modify: `docs/references/naming.md`

spec の「文書の規則」の各項目を反映する。最低限、次を直す。

- data-modeling.md
  - 4 つの層の表の silver の行: 責務を「1 つの source の entity を、きれいで整合した形にする」、単位を `source`、例を `slv_money_forward`
  - 「schema は、層と単位 (bronze と silver は source、gold 以降は domain) の組ごとに分ける」
  - `dozou.slv_finance.transactions` の例 → `dozou.slv_money_forward.transactions`
  - silver の節の冒頭 2 文 (source ごと、`slv_money_forward`)。「同じ domain の複数の source を共通の列名と型にそろえる」を消し、gold の節に「同じ entity を表す複数の source の `slv_<source>` を、dim と fact で union や名寄せして共通の列名と型にそろえる」を足す
  - gold を置く理由の 2 つ目を「silver は source ごとに分けたので、source をまたぐ統合と domain をまたぐ dim の置き場が silver にはない」の趣旨に
  - 最終更新日 2026-12-06
- naming.md
  - schema の `<単位>`: bronze と silver は source の名前 (`money_forward`)、gold と platinum は domain の名前 (`finance`)
  - model 名: silver は `<source>__<table 名>` (`money_forward__transactions`)、gold 以降は `<domain>__<table 名>` (`finance__fct_transactions`)。table 名は先頭の `<単位>__` を落とす。model 名に単位を入れる理由は同じ
  - 層ごとの table 名の表の silver の行: 「source の entity の名前 (複数形)」、例 `slv_money_forward.transactions`
  - 「silver の table 名に source を入れない」の節を「silver は source ごとに分け、統合は gold で行う」に置き換える。内容: silver の model は 1 つの source だけを読む。同じ entity の 2 つ目の source を取り込んだら、`slv_<source>` を足し、gold の dim と fact で統合する。table 名に source を入れないのは、schema 名に入っているためである
  - key の column の「silver の domain の key」→「silver の source の key」
  - 最終更新日 2026-12-06

- [ ] **Step 1: 2 つの文書を書き直す**

- [ ] **Step 2: 残りを確かめる**

Run: `grep -n "slv_finance\|silver 以降は domain\|domain ごとに entity" docs/references/*.md`
Expected: 出力なし

Run: `uv run --frozen pre-commit run pymarkdown --files docs/references/data-modeling.md docs/references/naming.md`
Expected: Passed

- [ ] **Step 3: Commit**

```bash
git add docs/references
git commit -m "docs: split silver by source and integrate sources in gold"
```

### Task 3: README の command と移行の手順

**Files:**

- Modify: `README.md` (`## dbt` の節)

- [ ] **Step 1: command を新しい名前にする**

`slv_finance` → `slv_money_forward`、`--select silver.finance` → `--select silver.money_forward` (説明の文の 2 か所も)。
`### unit test` の `_<domain>__unit_tests.yml` を、単位 (silver は source、gold 以降は domain) と分かる表現にする。例の path (`models/gold/sample/_sample__unit_tests.yml`) は残す。

- [ ] **Step 2: 移行の手順を足す**

`## dbt` の build の command の後に小節 (例: `### slv_finance からの移行`) を足し、人間が一度だけ行う手順を書く。

1. `uv run dbt build --select silver.money_forward ...` で新しい view を作る。
2. 行数を bronze と比べる。
3. DuckDB で lake を ATTACH し (README の既存の ATTACH の書き方に合わせる)、次を実行する。

```sql
DROP VIEW dozou.slv_finance.transactions;
DROP VIEW dozou.slv_finance.asset_snapshots;
DROP SCHEMA dozou.slv_finance;
```

dbt は名前の変わった model の古い view を消さないので、この手順が要ることを一文で書く。

- [ ] **Step 3: 手順を tmp の lake で確かめる**

`tmp/` の下に使い捨ての lake を作り (`load_fixture_bronze.py`)、Task 1 の前の model の形を再現するために、`CREATE SCHEMA dozou.slv_finance` と `CREATE VIEW dozou.slv_finance.transactions AS SELECT 1` などで旧 view を 2 つ作る。README の SQL をそのまま実行して error にならず、`duckdb_schemas()` に `slv_finance` が残らないことを確かめ、lake を消す。

Run: `uv run --frozen dbt ls --select silver.money_forward --project-dir transformation --profiles-dir transformation` (`DOZOU_LAKE_DIR` を `tmp/` の下に向ける)
Expected: `money_forward__transactions`、`money_forward__asset_snapshots`、4 つの data test、1 つの unit test

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs(readme): build slv_money_forward and drop slv_finance on the real lake"
```

### Task 4: 完了の確認と記録

- [ ] **Step 1: init.sh**

Run: `bash init.sh`
Expected: exit 0、step 6 に `PASS=2`、`ls tmp | grep -c dbt-unit-lake` = 0

- [ ] **Step 2: 完了基準 3 の grep**

Run: `grep -rn "slv_finance\|finance__transactions\|finance__asset_snapshots" transformation tests README.md docs/references --exclude-dir=target --exclude-dir=logs`
Expected: README の移行の手順の行だけ

- [ ] **Step 3: 人間に完了基準 5 を依頼する**

README の移行の手順を実データの lake で実行してもらい、build の結果、行数 (bronze と silver)、`slv_finance` が消えたことを受け取る。

- [ ] **Step 4: 記録**

`feature_list.json` の `silver-by-source` に `evidence` と `testedAt` を書き、`status` を `pass` にする。`claude-progress.md` に session の entry を足す (Interventions を含む)。commit し、push して PR を作る (本文に `Closes #17`)。
