# MoneyForward gold models Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `gld_finance` に `dim_category`、`fct_transactions`、`fct_asset_snapshots` を table で作り、sample の model を消す。

**Architecture:** 3 つの dbt model を `transformation/models/gold/finance/` に置き、silver の `money_forward__transactions` と `money_forward__asset_snapshots` だけを `ref` する。`category_key` の hash の式は macro 1 つにまとめ、dim と fact が同じ式を使う。振る舞いは dbt の unit test (変換の規則) と pytest (本物の DuckLake への build) で確かめる。

**Tech Stack:** dbt-core + dbt-duckdb (DuckLake)、DuckDB SQL、pytest、dlt (fixture の bronze の取り込み)。

**Spec:** `docs/superpowers/specs/2026-12-07-finance-gold-design.md`

## Global Constraints

- 名前は naming.md に従う: model 名 `finance__<table>`、table は `gld_finance.<table>`、dim の key は `category_key`、月の column は `<出来事>_month` (値は月の 1 日の date)。
- 3 つの model は table (gold の既定)。incremental にしない。
- gold は silver だけを `ref` する。bronze を直接読まない。
- model の出力に実行ごとに変わる値を入れない。surrogate key は hash (`row_number()` や UUID を使わない)。
- YAML の column と `data_type` は手で書かず `bash transformation/scripts/dbt_yaml.sh apply` で写す。model と column の description は日本語、常体、technical term は英語、識別子は `` ` `` で囲み、1 行で書く (`>` で折り返さない)。
- SQL は SQLFluff の規則 (小文字、120 文字以内) に従う。`uv run --frozen pre-commit run --all-files` が pass する状態で commit する。
- pytest は `.claude/rules/pytest.md` に従う (class、`test_<behavior>`、Given/When/Then、`criterion` marker は `finance-gold` と spec の番号)。
- test は `tmp_path` の lake だけを使う。実データの lake、`tmp/data/`、`.dlt/secrets.toml` に触れない。

## Review Focus

- 分類の大項目か中項目が NULL の明細: `category_key` が NULL にならず、NULL と空文字列や他の組と別の key になり、`relationships` が pass する。→ Task 1 の `test_keys_categories_with_a_null_part`。
- 同じ大項目で中項目だけが違う組、区切りをまたいで同じ連結になる組: 別の key になる。→ Task 1 の unit test の入力に含める。
- 当月 (月末の行がまだない月) の資産: その月の最新の行の値と `snapshot_date` が入る。→ Task 3 の unit test と、fixture の 2026-03-03。
- 収入の行 (正の金額): fact に残る (支出だけにしない)。→ Task 2 の unit test。
- bronze の過去の月から明細が消えた後の再 build: gold からも消える。→ Task 4 の `test_reflects_bronze_changes_to_past_months`。

---

## 共通の参照

fixture の bronze (`load_fixture_bronze`) からの期待値:

- silver の明細 7 行。うち振替かつ計算対象外が 2 行 (`fixtureJan…0003`、`fixtureFeb…0002`) なので、`fct_transactions` は 5 行。
- 分類の組は 6 つ: (食費, 食料品)、(収入, 給与)、(未分類, 未分類)、(食費, カフェ)、(教養・教育, 書籍)、(水道・光熱費, 電気代)。
- `is_latest_in_month` の行は 2025-12-31、2026-01-31、2026-02-28、2026-03-03 なので、`fct_asset_snapshots` は 4 × 7 = 28 行。

新しい pytest の file は `tests/transformation/test_finance_gold_build.py`、class は `TestFinanceGold`。
`table_type` と `columns` は既存のもの (`test_money_forward_silver_build.py` の `table_type`、`dbt_helpers.columns`) を使う。`table_type` を 2 つの file で使うので、Task 1 で `dbt_helpers.py` に移す (同じ helper を 2 つの file に書かない)。

---

### Task 1: `dim_category` と `category_key` の macro

**Files:**

- Create: `transformation/macros/category_key.sql`
- Create: `transformation/models/gold/finance/finance__dim_category.sql`
- Create: `transformation/models/gold/finance/_finance__models.yml`
- Create: `transformation/models/gold/finance/_finance__unit_tests.yml`
- Create: `tests/transformation/test_finance_gold_build.py`
- Modify: `tests/transformation/dbt_helpers.py` (`table_type` を移す)、`tests/transformation/test_money_forward_silver_build.py` (import に変える)
- Modify: `tests/transformation/test_dbt_project_build.py` (2.2 の schema の期待値に `gld_finance` を足す)

**Interfaces:**

- Produces: macro `category_key(major_category, minor_category)` → SQL の式 (VARCHAR)。2 つの引数は column の式。NULL と空文字列を区別し、NULL を含んでも NULL を返さない、区切りをまたいで衝突しない式 (例: 2 要素の list を JSON にして `md5`)。
- Produces: `dozou.gld_finance.dim_category` (`category_key` VARCHAR、`major_category` VARCHAR、`minor_category` VARCHAR)。
- Produces: `dbt_helpers.table_type(con, schema, table) -> str | None`。

- [ ] **Step 1: test を書く**

`test_finance_gold_build.py` の先頭に `DIM_CATEGORY_COLUMNS = [("category_key", "VARCHAR"), ("major_category", "VARCHAR"), ("minor_category", "VARCHAR")]`。

```python
@pytest.mark.criterion("finance-gold", "2.1")
def test_writes_dim_category_as_a_table(self, dbt_env, tmp_path):
    # Given: load_fixture_bronze  # When: dbt build
    # Then
    assert result.success
    assert table_type(con, "gld_finance", "dim_category") == "BASE TABLE"
    assert columns(con, "gld_finance", "dim_category") == DIM_CATEGORY_COLUMNS

@pytest.mark.criterion("finance-gold", "2.2")
def test_lists_each_category_of_silver_once(self, dbt_env, tmp_path):
    # Then: (major, minor) の集合 == 共通の参照の 6 組、行数 6、category_key は NULL なしで 6 種類

def test_keys_categories_with_a_null_part(self, dbt_env, tmp_path):
    # Given: load_fixture_bronze の後、inbox の JAN の "食料品" を "" に rewrite し、
    #        ingestion.money_forward.run(inbox.as_uri(), lake_dir, tmp_path / "pipelines") で取り込み直す
    # Then: dim_category に minor_category IS NULL の行があり、その category_key は NULL でない;
    #       category_key の種類数 == 行数
```

unit test `finance__dim_category__lists_each_category_once` (`_finance__unit_tests.yml`): given `ref('money_forward__transactions')` に (食費, 食料品) を 2 行、(食費, カフェ)、(a, bc)、(ab, c) の計 5 行。expect は `major_category`、`minor_category` だけの 4 行。

- [ ] **Step 2: 失敗を確かめる**

Run: `uv run --frozen pytest tests/transformation/test_finance_gold_build.py -q`
Expected: FAIL (`gld_finance.dim_category` がない)

- [ ] **Step 3: macro と model を書く**

`finance__dim_category.sql`: `ref('money_forward__transactions')` から `select distinct` で組を取り、`{{ category_key('major_category', 'minor_category') }} as category_key` を足す。
`bash transformation/scripts/dbt_yaml.sh apply` で `_finance__models.yml` に column を写し、model と column の description を書き、`category_key` に `unique` と `not_null` を付ける。
`table_type` を `dbt_helpers.py` に移し、silver の test は import する。
`test_dbt_project_build.py` 2.2 の `schemas` の期待値を `["gld_finance", "gld_sample", "main", "slv_money_forward", "slv_sample"]` にする。

- [ ] **Step 4: pass を確かめる**

Run: `uv run --frozen pytest tests/transformation -q` → all passed
Run: `uv run --frozen pre-commit run --all-files` → Passed (dbt YAML、sqlfluff を含む)

- [ ] **Step 5: Commit** (`feat: add the finance category dim`)

---

### Task 2: `fct_transactions`

**Files:**

- Create: `transformation/models/gold/finance/finance__fct_transactions.sql`
- Modify: `_finance__models.yml`、`_finance__unit_tests.yml`、`test_finance_gold_build.py`

**Interfaces:**

- Consumes: macro `category_key` (Task 1)、`gld_finance.dim_category`。
- Produces: `dozou.gld_finance.fct_transactions` の column (この順): `transaction_id` VARCHAR、`transaction_date` DATE、`transaction_month` DATE、`category_key` VARCHAR、`description` VARCHAR、`amount_jpy` BIGINT、`financial_institution` VARCHAR、`memo` VARCHAR。

- [ ] **Step 1: test を書く**

```python
@pytest.mark.criterion("finance-gold", "2.1")
def test_writes_fct_transactions_as_a_table(self, dbt_env, tmp_path):
    # Then: BASE TABLE、columns == FCT_TRANSACTION_COLUMNS (上の順)

@pytest.mark.criterion("finance-gold", "2.2")
def test_keeps_the_calculated_non_transfer_transactions(self, dbt_env, tmp_path):
    # Then: fct の (transaction_id, transaction_date, description, amount_jpy, financial_institution, memo)
    #       == silver の `where not is_transfer and is_calculation_target` の同じ列 (ORDER BY 1)、5 行;
    #       transaction_month == date_trunc('month', transaction_date) が全行で成り立つ;
    #       fct inner join dim_category using (category_key) の行数 == 5
```

unit test `finance__fct_transactions__keeps_calculated_non_transfer_transactions`: given の silver 4 行 = 支出 (計算対象、振替でない、2026-01-28)、収入 (正の金額、2026-02-01)、振替 (is_transfer true)、計算対象外 (is_calculation_target false、振替でない)。expect は前 2 行の `transaction_id`、`amount_jpy`、`transaction_month` (2026-01-01、2026-02-01)。

- [ ] **Step 2: 失敗を確かめる** — `pytest tests/transformation/test_finance_gold_build.py -q` が FAIL

- [ ] **Step 3: model を書く**

silver を `where not is_transfer and is_calculation_target` で絞り、`date_trunc('month', transaction_date)::date as transaction_month` と `{{ category_key('major_category', 'minor_category') }} as category_key` を足す。YAML は apply で写し、description を書き、`transaction_id` に `unique`/`not_null`、`category_key` に `relationships` (`to: ref('finance__dim_category')`、`field: category_key`) を付ける。

- [ ] **Step 4: pass を確かめる** — `pytest tests/transformation -q` all passed、`pre-commit run --all-files` Passed

- [ ] **Step 5: Commit** (`feat: add the finance transaction fact`)

---

### Task 3: `fct_asset_snapshots`

**Files:**

- Create: `transformation/models/gold/finance/finance__fct_asset_snapshots.sql`
- Modify: `_finance__models.yml`、`_finance__unit_tests.yml`、`test_finance_gold_build.py`

**Interfaces:**

- Produces: `dozou.gld_finance.fct_asset_snapshots` の column (この順): `snapshot_month` DATE、`asset_type` VARCHAR、`snapshot_date` DATE、`amount_jpy` BIGINT。`asset_type` の値は `cash_and_deposits`、`stocks`、`investment_trusts`、`bonds`、`crypto`、`pension`、`points`。

- [ ] **Step 1: test を書く**

```python
@pytest.mark.criterion("finance-gold", "2.1")
def test_writes_fct_asset_snapshots_as_a_table(self, dbt_env, tmp_path):
    # Then: BASE TABLE、columns == FCT_ASSET_SNAPSHOT_COLUMNS

@pytest.mark.criterion("finance-gold", "2.3")
def test_keeps_the_latest_snapshot_of_each_month_by_asset_type(self, dbt_env, tmp_path):
    # Then: 28 行; 各月 7 行で asset_type の集合が上の 7 つ;
    #       snapshot_date の集合 == {2025-12-31, 2026-01-31, 2026-02-28, 2026-03-03};
    #       (2026-03-01, 'cash_and_deposits') の amount_jpy == 500000、snapshot_date == 2026-03-03;
    #       silver の is_latest_in_month の行を unpivot した (snapshot_date, asset_type, amount_jpy) と全行一致
```

unit test `finance__fct_asset_snapshots__keeps_the_latest_snapshot_by_asset_type`: given の silver 2 行 = 2026-03-02 (`is_latest_in_month` false) と 2026-03-03 (true)、7 種類と `total_jpy` に別々の値。expect は 2026-03-03 の 7 行 (`snapshot_month` 2026-03-01、`asset_type`、`snapshot_date`、`amount_jpy`)。`total_jpy` の値は出ない。

- [ ] **Step 2: 失敗を確かめる** — FAIL

- [ ] **Step 3: model を書く**

`where is_latest_in_month` で絞り、DuckDB の `unpivot` で 7 つの `_jpy` column を縦にし、`asset_type` は column 名から `_jpy` を落とす。`snapshot_month` は `date_trunc('month', snapshot_date)::date`。YAML は apply で写し、description を書き、(`snapshot_month`, `asset_type`) の組の一意性の test と、両 column の `not_null` を付ける (package を足さない。例: model の `data_tests` に `unique` を `column_name: "snapshot_month || '|' || asset_type"` で置く)。

- [ ] **Step 4: pass を確かめる** — `pytest tests/transformation -q` all passed、`pre-commit run --all-files` Passed

- [ ] **Step 5: Commit** (`feat: add the finance asset snapshot fact`)

---

### Task 4: 再 build の振る舞いと data test

**Files:**

- Modify: `tests/transformation/test_finance_gold_build.py`、`tests/transformation/dbt_helpers.py`

**Interfaces:**

- Consumes: Task 1〜3 の 3 つの table。
- Produces: `dbt_helpers.gold_rows(con) -> dict[str, list[tuple]]` (key は `dim_category`、`fct_transactions`、`fct_asset_snapshots`、値は各 table の全行を `ORDER BY ALL`)。Task 5 も使う。

- [ ] **Step 1: test を書く**

```python
@pytest.mark.criterion("finance-gold", "2.4")
def test_reflects_bronze_changes_to_past_months(self, dbt_env, tmp_path, monkeypatch):
    # Given: load_fixture_bronze(lake, tmp_path); dbt build;
    #        inbox (tmp_path / "inbox") の JAN で drop_line(..., "架空カフェ"),
    #        JAN の "-1200" を "-1300" に rewrite,
    #        資産推移月次.csv の "2026/01/31","1050000","460000" を "2026/01/31","1060000","470000" に rewrite;
    #        run(inbox.as_uri(), lake, tmp_path / "pipelines") で取り込み直す
    # When: dbt build
    # Then: 別の lake (tmp_path / "fresh_lake") に、同じ変形済みの inbox を run で 1 回取り込み、
    #       DOZOU_LAKE_DIR をそこに向けて build した gold_rows と一致する;
    #       fct_transactions に description == "架空カフェ" の行がない、"架空ストア" の行の amount_jpy == -1300;
    #       (2026-01-01, 'cash_and_deposits') の amount_jpy == 470000

@pytest.mark.criterion("finance-gold", "2.5")
def test_changes_nothing_when_built_twice(self, dbt_env, tmp_path):
    # Then: 2 回目の build の後の gold_rows == 1 回目の後、どの table も空でない

@pytest.mark.criterion("finance-gold", "2.6")
def test_runs_the_key_and_relationship_tests(self, dbt_env, tmp_path):
    # Then: attached_node が model.dozou.finance__ で始まる test の (test_metadata.name, attached_node) に
    #       unique/not_null × dim_category.category_key、unique/not_null × fct_transactions.transaction_id、
    #       relationships × fct_transactions、fct_asset_snapshots の組の unique が含まれ、全部 status == "pass"
```

- [ ] **Step 2: 実行する**

Run: `uv run --frozen pytest tests/transformation/test_finance_gold_build.py -q`
Expected: pass する (Task 1〜3 で振る舞いはできている)。pass しなければ model を直す。RED を見るため、`test_reflects_bronze_changes_to_past_months` の期待値の -1300 を一時的に -1200 にして FAIL を確かめ、戻す。

- [ ] **Step 3: Commit** (`test: check the finance gold rebuild and data tests`)

---

### Task 5: sample の model を消し、既存の test を付け替える

**Files:**

- Delete: `transformation/models/silver/sample/`、`transformation/models/gold/sample/`
- Modify: `tests/transformation/test_dbt_project_build.py`

**Interfaces:**

- Consumes: `gld_finance` の 3 つの table。

- [ ] **Step 1: sample を消す** — 2 つの directory を `git rm -r`。

- [ ] **Step 2: `test_dbt_project_build.py` を直す** (確かめていることは変えず、対象と期待値だけ)

- `SAMPLE_TABLES` / `sample_rows` を消し、`dbt_helpers.gold_rows` (Task 4) を使う。
- 2.2: 関数名を `test_writes_the_models_with_the_naming_rules` にする。`schemas == ["gld_finance", "main", "slv_money_forward"]`。tables の query の schema を `('gld_finance', 'slv_money_forward')` にし、期待値を `gld_finance` の `dim_category`、`fct_asset_snapshots`、`fct_transactions` (BASE TABLE) と `slv_money_forward` の 2 つの VIEW にする。sample の行の比較は「`gold_rows` のどの table も空でない」にする。
- 2.3: `ducklake_list_files('dozou', 'fct_transactions', schema => 'gld_finance')`。
- 2.4、2.5、`test_writes_to_the_lake_named_by_the_env_on_each_call`: `sample_rows` を `gold_rows` に、fct_examples の行数 100 の assert を、`fct_transactions` の行数 5 の assert にする。
- 2.6 の parametrize の path は変えない。

- [ ] **Step 3: 確かめる**

Run: `uv run --frozen pytest tests/transformation -q` → all passed
Run: `grep -rn "sample__examples\|sample__fct_examples\|slv_sample\|gld_sample" transformation tests init.sh README.md --exclude-dir=target --exclude-dir=logs`
Expected: README.md の 59 行目だけが出る (Task 6 で消す)

- [ ] **Step 4: Commit** (`refactor: remove the sample models`)

---

### Task 6: docs と、init.sh での確認

**Files:**

- Modify: `docs/references/naming.md`、`README.md`

- [ ] **Step 1: naming.md** — 「日付と日時の column」に `月は <出来事>_month とし、値はその月の 1 日の date にする (transaction_month、snapshot_month)` と理由 (date のまま月で join と並べ替えができる) を足す。schema の命名の sample の例外の行を消す。最終更新日を 2026-12-08 にする。

- [ ] **Step 2: README.md の dbt の節** — silver の build command を、spec の「実データの lake での実行」の command (`--select silver.money_forward gold.finance`) に置き換え、sample の model に触れた 2 行を消す。unit test の節の例から `models/gold/sample/_sample__unit_tests.yml` を `models/gold/finance/_finance__unit_tests.yml` に変える。

- [ ] **Step 3: 完了基準 1、3、4、5 を確かめる**

Run: `bash init.sh` → exit 0、step 6 で `finance__` の unit test 3 つが PASS、`ls tmp | grep -c lake` = 0
完了基準 3: `_finance__unit_tests.yml` の期待値を 1 か所壊して `bash init.sh` の step 6 相当 (README の unit test の block) が exit 1、`ls tmp | grep -c lake` = 0、戻す。
Run: 完了基準 4 の grep → 何も出力しない
Run: `uv run --frozen pre-commit run --all-files` → Passed (pymarkdown を含む)

- [ ] **Step 4: Commit** (`docs: describe the finance gold build`)

---

完了基準 6 (実データの lake での build と DuckDB UI の確認) は人間が行う。agent は README の command と spec の可視化の例を案内する。
