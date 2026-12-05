# dbt-osmosis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** dbt-osmosis で source と model の YAML に全 column を `data_type` 付きで載せ、silver と gold の description を書き、pre-commit で YAML と model のずれと空の description を止める。

**Architecture:** `transformation/scripts/dbt_yaml.sh` が `tmp/` に使い捨ての lake を作り、fixture の bronze を load し、`dbt run --empty` の後に dbt-osmosis を `check` か `apply` で動かす。`check` は続けて `transformation/scripts/check_descriptions.py` で `manifest.json` を読み、silver と gold の空の description を報告する。pre-commit の local hook が `check` を呼ぶ。

**Tech Stack:** dbt-core 1.12、dbt-duckdb (DuckLake)、dbt-osmosis 1.6 系、dlt、pre-commit、pytest、bash。

**Spec:** `docs/superpowers/specs/2026-12-06-dbt-osmosis-design.md`

## Global Constraints

- 実データの lake (`~/.local/share/dozou/`) を開かない。`DOZOU_LAKE_DIR` は必ず `tmp/` の下 (script) か `tmp_path` (pytest) に向ける。`.dlt/secrets.toml` を読まない。
- script が終わった後 (成功でも失敗でも)、`tmp/` に lake を残さない (`trap`)。
- unit test の YAML (`_<unit>__unit_tests.yml`) を書き換えない。
- dbt-osmosis が書き出した YAML の書式を正とする。書式を整える処理を dbt-osmosis の外に置かない。
- description は日本語、常体、technical term は英語、識別子は `` ` `` で囲む (`docs/references/data-modeling.md` の「description の言語」)。既存の description の意味は変えない。
- bronze (source) の column の description は任意。silver と gold の model と column の description は必須。
- `data_type` は DuckDB が返す大文字のまま書く (`VARCHAR`、`BIGINT`、`DATE`、`BOOLEAN`)。`--output-to-lower` は付けない (spike、2026-12-06)。
- pytest の test は `.claude/rules/pytest.md` に従う。
- 依存は `uv.lock` で固定し、`uv run --frozen` で呼ぶ。

## Spike で確かめたこと (2026-12-06、scratchpad、repo は無変更)

- `uv run --with dbt-osmosis` で dbt-osmosis 1.6.0 (sqlglot 30.34.0) が今の環境に入った。
- path の規則は `"_{parent}__models.yml"` を使う。spec の `{node.fqn[-2]}` は Python の `str.format` で負の index を使えず、`TypeError` になる。`{parent}` は model の SQL がある directory 名である。
- `:memory:` の DuckDB に attach した DuckLake から column と型を読めた。`catalog.json` の代用は要らない。
- `yaml refactor --dry-run --check` は、変更があれば exit 1、`--auto-apply` の後に再び流すと exit 0 (約 5 秒)。unit test の YAML は変わらなかった。
- 書き出しで、`version: 2` の後の空行と先頭の comment が消え、長い description は折り返され、`>` の複数行の description は `>-` になり行の継ぎ目に半角空白が入る。
- `dbt-osmosis analyze docs --fail-on-gaps` は description のある column も未記載と数え、`meta` がないことも gap にする。description の check には使わない。

## Review Focus

1. **`>` の description の継ぎ目の空白**: apply で「…行になる。 当月では…」のように日本語の文の間に半角空白が入る。人が読む辞書として不自然なので、apply の後にその description を 1 行に書き直し、check がまだ通ることを確かめる (Task 3 Step 3)。
2. **source の column の並び**: bronze の column は DuckDB が返す順 (`is_calculation_target` が先頭) で書かれる。並べ替えると check が落ちるので、手で並べ替えない (Task 1 Step 6)。
3. **description が空白だけ**: `description: " "` は空と同じに扱う (Task 2 の parametrize)。
4. **model の description だけが空**: column がすべて書かれていても、model の description が空なら報告する (Task 2 の parametrize)。
5. **YAML に載っていない column**: manifest に現れない column は description の check では見えない。column の網羅は dbt-osmosis の check が受け持つので、hook は必ず両方を流し、どちらかが落ちれば exit 1 にする (Task 2 Step 5、Task 4 Step 3)。

---

### Task 1: dbt-osmosis を入れ、全 column と `data_type` を YAML に載せる

**Files:**

- Modify: `pyproject.toml` (`[dependency-groups] dev`)、`uv.lock`
- Modify: `transformation/dbt_project.yml`
- Create: `transformation/scripts/dbt_yaml.sh`
- Modify (apply の出力): `transformation/models/bronze/money_forward/_money_forward__sources.yml`、`transformation/models/silver/money_forward/_money_forward__models.yml`、`transformation/models/silver/sample/_sample__models.yml`、`transformation/models/gold/sample/_sample__models.yml`

**Interfaces:**

- Produces: `bash transformation/scripts/dbt_yaml.sh check|apply` (repo の root から呼ぶ。他の引数は exit 2 と usage)。Task 2 が `check` の末尾に description の check を足す。

- [ ] **Step 1: 依存を足す**

Run: `uv add --dev dbt-osmosis`
Expected: `uv.lock` が更新され、`uv run --frozen dbt-osmosis --help` が usage を出す。`uv run --frozen pytest -q` が今までどおり通る (dbt-core の version が変わらないことを `uv run --frozen dbt --version` で確かめる)。

- [ ] **Step 2: `dbt_project.yml` に path の規則を書く**

`models: dozou:` の直下に `+dbt-osmosis: "_{parent}__models.yml"` を、末尾に次を足す。どちらにも、spec を指す 1 行の comment を付ける。

```yaml
vars:
  dbt-osmosis:
    sources:
      money_forward: "bronze/money_forward/_money_forward__sources.yml"
```

- [ ] **Step 3: `transformation/scripts/dbt_yaml.sh` を書く**

`init.sh` の step 6 と同じ形にする: `set -euo pipefail`、repo の root に `cd`、`mkdir -p tmp`、`lake="$(mktemp -d "$PWD/tmp/dbt-yaml-lake.XXXXXX")"`、`trap 'rm -rf "$lake"' EXIT`、`export DOZOU_LAKE_DIR="$lake"`、`export DBT_TARGET_PATH="$lake/target" DBT_LOG_PATH="$lake/logs"`。
続けて `uv run --frozen python tests/transformation/load_fixture_bronze.py "$lake"`、`uv run --frozen dbt run --empty --project-dir transformation --profiles-dir transformation`、mode に応じて次を実行する。

- `check`: `uv run --frozen dbt-osmosis yaml refactor --project-dir transformation --profiles-dir transformation --dry-run --check`
- `apply`: `uv run --frozen dbt-osmosis yaml refactor --project-dir transformation --profiles-dir transformation --auto-apply`

dbt と dlt の出力は残す (失敗の原因を読めるように)。file の先頭の comment に、何をする script か、spec の path、実データの lake を開かないことを書く。

- [ ] **Step 4: check が落ちることを確かめる**

Run: `bash transformation/scripts/dbt_yaml.sh check; echo "exit=$?"; ls tmp | grep -c dbt-yaml-lake`
Expected: `Would write changes to` が 4 file 分出て `exit=1`。lake の数は `0`。

- [ ] **Step 5: apply する**

Run: `bash transformation/scripts/dbt_yaml.sh apply && git status --short transformation`
Expected: 上の 4 つの YAML だけが `M`。`_*__unit_tests.yml` は変わらない。

- [ ] **Step 6: diff を読む**

- source の YAML に、transactions の 14 column (`_source_file_name`、`source_month`、`_dlt_load_id`、`_dlt_id` を含む) と asset_snapshots の 12 column が `data_type` 付きで載っている。並び順は手で変えない。
- 消えた先頭の comment (`# The bronze layer that ingestion/money_forward.py writes with dlt. dbt only reads it.`) は、source の description がすでに同じことを言っているので、移さずに消してよい。
- 既存の description の文言が変わっていない (改行と折り返しの違いだけ)。

- [ ] **Step 7: check が通ることを確かめる**

Run: `bash transformation/scripts/dbt_yaml.sh check; echo "exit=$?"`
Expected: `exit=0`。

- [ ] **Step 8: Commit**

```bash
git add pyproject.toml uv.lock transformation/dbt_project.yml transformation/scripts/dbt_yaml.sh transformation/models
git commit -m "feat: list every column and data type in the dbt YAML with dbt-osmosis"
```

### Task 2: silver と gold の空の description を報告する

**Files:**

- Create: `transformation/scripts/check_descriptions.py`
- Create: `tests/transformation/scripts/test_check_descriptions_parse.py`
- Modify: `transformation/scripts/dbt_yaml.sh` (`check` の末尾)

**Interfaces:**

- Consumes: Task 1 の `dbt_yaml.sh` と、`dbt run --empty` が `$DBT_TARGET_PATH/manifest.json` に書く manifest。
- Produces:
  - `find_missing_descriptions(manifest: dict) -> list[str]`: project `dozou` の model のうち、description が空 (空白だけを含む) のものを `"<model>"`、column の description が空のものを `"<model>.<column>"` で返す。順序は model 名、column は YAML の順。bronze の source は対象外 (source は model ではないので、`resource_type == "model"` だけを見ればよい)。
  - `main(argv: list[str]) -> int`: `argv[0]` の manifest の path を読み、欠けがあれば `missing description: <name>` を 1 行ずつ stderr に出して 1、なければ 0 を返す。`if __name__ == "__main__": sys.exit(main(sys.argv[1:]))`。

- [ ] **Step 1: failing test を書く**

`tests/transformation/scripts/test_check_descriptions_parse.py`。module docstring、`find_missing_descriptions` の import (`from transformation.scripts.check_descriptions import find_missing_descriptions`)、manifest の dict を作る helper `manifest(*models: dict) -> dict` と `model(name: str, description: str, columns: dict[str, str], package: str = "dozou") -> dict` を file の先頭に置く。class は `TestFindMissingDescriptions`。marker は付けない (補助の test)。

```python
def test_returns_nothing_when_every_description_is_written(self):
    # When / Then
    assert find_missing_descriptions(manifest(model("a__x", "説明", {"id": "ID"}))) == []

@pytest.mark.parametrize(
    ("models", "expected"),
    [
        # the column description is empty
        ([model("a__x", "説明", {"id": "ID", "label": ""})], ["a__x.label"]),
        # the column description is only whitespace
        ([model("a__x", "説明", {"id": " \n"})], ["a__x.id"]),
        # only the model description is empty
        ([model("a__x", "", {"id": "ID"})], ["a__x"]),
        # several models, reported in model name order
        ([model("b__y", "説明", {"v": ""}), model("a__x", "", {"id": ""})], ["a__x", "a__x.id", "b__y.v"]),
    ],
)
def test_reports_each_missing_description(self, models, expected):
    # When / Then
    assert find_missing_descriptions(manifest(*models)) == expected

def test_ignores_models_of_other_packages(self):
    # When / Then
    assert find_missing_descriptions(manifest(model("pkg__x", "", {"id": ""}, package="other"))) == []
```

helper の `manifest` は `{"nodes": {f"model.{package}.{name}": {...}}}` を作り、各 node に `resource_type: "model"`、`package_name`、`name`、`description`、`columns: {col: {"name": col, "description": desc}}` を入れる。test 用に、`resource_type: "test"` の node も 1 つ混ぜ、無視されることを最初の test で確かめる。

- [ ] **Step 2: 落ちることを確かめる**

Run: `uv run --frozen pytest tests/transformation/scripts -q`
Expected: `ModuleNotFoundError` (`transformation.scripts.check_descriptions`) で FAIL。

- [ ] **Step 3: `transformation/scripts/check_descriptions.py` を書く**

上の Interfaces の 2 つの関数。module docstring に、何を確かめるか、column の網羅は dbt-osmosis の check が受け持つこと、spec の path を書く。

- [ ] **Step 4: 通ることを確かめる**

Run: `uv run --frozen pytest tests/transformation/scripts -q`
Expected: 6 passed。import が `tests/transformation` に隠されて失敗するときは、`tests/conftest.py` の `sys.path` を見て原因を直し、`__init__.py` は置かない。

- [ ] **Step 5: `dbt_yaml.sh check` に組み込む**

`check` では、dbt-osmosis の check の exit code を変数に取り (`set -e` で止まらないように)、続けて `uv run --frozen python transformation/scripts/check_descriptions.py "$DBT_TARGET_PATH/manifest.json"` を流し、どちらかが 0 以外なら exit 1 にする。両方の結果を毎回出す。

- [ ] **Step 6: 今の YAML で落ちることを確かめる**

Run: `bash transformation/scripts/dbt_yaml.sh check; echo "exit=$?"`
Expected: `missing description: money_forward__transactions.transaction_date` などが出て `exit=1`。dbt-osmosis の check は通っている。

- [ ] **Step 7: Commit**

```bash
git add transformation/scripts tests/transformation/scripts
git commit -m "feat: report empty descriptions of the silver and gold models"
```

### Task 3: silver と gold の description を書く

**Files:**

- Modify: `transformation/models/silver/money_forward/_money_forward__models.yml`、`transformation/models/silver/sample/_sample__models.yml`、`transformation/models/gold/sample/_sample__models.yml`

**Interfaces:**

- Consumes: Task 2 の `dbt_yaml.sh check`。

- [ ] **Step 1: 各 column の意味を確かめる**

`ingestion/money_forward.py` (bronze の column と CSV の列の対応)、silver の SQL、`docs/references/naming.md` を読む。

- [ ] **Step 2: description を書く**

Step 6 の出力に出た model と column のすべてに書く。既存の description は意味を変えない。silver の column は、bronze のどの column (CSV のどの列) から来たか、値の意味 (`is_transfer`、`is_calculation_target` は MoneyForward の「振替」「計算対象」) を書く。

- [ ] **Step 3: `>` の継ぎ目を直す**

Task 1 の apply で `>-` になり、日本語の文の間に半角空白が入った description (`is_latest_in_month`) を、空白のない文に書き直す。1 行で書いてよい。

- [ ] **Step 4: check が通ることを確かめる**

Run: `bash transformation/scripts/dbt_yaml.sh check; echo "exit=$?"`
Expected: `exit=0`。dbt-osmosis が書式を変えたがる (`Would write`) ときは、`apply` を流して書式をそれに合わせ、diff で文言が変わっていないことを確かめてから再び check する。

- [ ] **Step 5: Commit**

```bash
git add transformation/models
git commit -m "docs: describe every silver and gold column"
```

### Task 4: pre-commit の hook と文書

**Files:**

- Modify: `.pre-commit-config.yaml`
- Modify: `README.md` (`## dbt`)
- Modify: `docs/references/data-modeling.md`

- [ ] **Step 1: hook を足す**

`repo: local` の末尾に次を足す。

```yaml
      - id: dbt-yaml
        name: dbt YAML (dbt-osmosis and descriptions)
        entry: bash transformation/scripts/dbt_yaml.sh check
        language: system
        pass_filenames: false
        require_serial: true
        files: ^(transformation/|ingestion/|tests/fixtures/|tests/transformation/load_fixture_bronze\.py$)
```

- [ ] **Step 2: 通ること、対象外で Skipped になることを確かめる (完了基準 1 の一部、6)**

Run: `uv run --frozen pre-commit run dbt-yaml --all-files; echo "exit=$?"` → `Passed`、`exit=0`。
Run: `uv run --frozen pre-commit run dbt-yaml --files README.md` → `Skipped`。

- [ ] **Step 3: 壊して落ちることを確かめる (完了基準 3、4、5)**

それぞれ加えた後に `uv run --frozen pre-commit run dbt-yaml --all-files; echo "exit=$?"; ls tmp | grep -c dbt-yaml-lake` を流し、`Failed`、`exit=1`、lake `0` を記録してから `git checkout -- <file>` で戻す。

1. `money_forward__transactions.sql` の select に `1 as probe_column` を足す。この状態で `bash transformation/scripts/dbt_yaml.sh apply` を流し、YAML に `probe_column` が `data_type: INTEGER` で載ること、`git status` に unit test の YAML が出ないことも記録する (完了基準 5)。
2. `_money_forward__models.yml` から `memo` の column を消す。
3. `_money_forward__models.yml` の `amount_jpy` の description を消す。

最後に `git status --short` が空であることを確かめる。

- [ ] **Step 4: 文書を書く**

- README.md の `## dbt` に `### YAML` の節を足す。YAML に全 column を `data_type` 付きで載せること、silver と gold は description が必須なこと、hook (`dbt-yaml`) が何を確かめどの path の変更で動くか、model を変えたら `bash transformation/scripts/dbt_yaml.sh apply` で column を足してから description を書くこと、script は `tmp/` の使い捨ての lake を使い実データの lake を開かないこと。
- `docs/references/data-modeling.md` の「description の言語」の前に節を足し、YAML に全 column を `data_type` 付きで載せ、silver 以降は model と column の description を必須、bronze は任意とする規則と理由 (人と agent が読む data の辞書、data test の土台) を書く。最終更新日を 2026-12-06 にする。

- [ ] **Step 5: init.sh を流す (完了基準 1)**

Run: `bash init.sh; echo "exit=$?"`
Expected: step 4 に `dbt YAML (dbt-osmosis and descriptions)....Passed`、`exit=0`。

- [ ] **Step 6: Commit**

```bash
git add .pre-commit-config.yaml README.md docs/references/data-modeling.md
git commit -m "feat: check the dbt YAML in pre-commit"
```

### Task 5: 記録

- [ ] `feature_list.json` の `dbt-osmosis` に、完了基準ごとの command と結果を `evidence` に書き、`testedAt` を入れ、`status` を `pass` にする。
- [ ] spec の「設計」の path の規則を `{parent}` に直し、spike で分かったこと (`{node.fqn[-2]}` が使えない、`catalog.json` の代用は不要) を 1 行ずつ足す。
- [ ] `claude-progress.md` に session の entry を書く (Interventions を漏れなく)。
- [ ] commit し、push して PR を作る。
