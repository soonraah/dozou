# dbt project Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `transformation/` に dbt project を置き、sample の model で dbt-duckdb が DuckLake (`dozou`) に view と table を規則どおりの名前で書き込めることを、pytest で確かめる。

**Architecture:** 骨組みは `dbt init dozou --skip-profile-setup` で作り、`transformation/` に移す。`profiles.yml` は `:memory:` の DuckDB に DuckLake を `dozou` として attach し、lake の場所は `DOZOU_LAKE_DIR` から読む。schema と table の名前は、model の path と名前から 2 つの macro で決める。test は `dbtRunner` で dbt を呼び、`tmp_path` の lake を素の DuckDB で開いて確かめる。

**Tech Stack:** uv、dbt-core 1.12.7、dbt-duckdb 1.11.1、DuckDB 1.5.6 (DuckLake、sqlite の catalog)、dlt 1.32.0 (Task 4 の bronze を作るためだけ)、pytest

**Spec:** [docs/superpowers/specs/2026-12-05-dbt-project-design.md](../specs/2026-12-05-dbt-project-design.md)

## Global Constraints

- agent と test は、実データの lake (`~/.local/share/dozou/`) を読まず、書かない。dbt を実行するときは、必ず `DOZOU_LAKE_DIR` を `tmp_path` か scratchpad の下に向ける。
- test は [.claude/rules/pytest.md](../../../.claude/rules/pytest.md) に従う (class、`test_<BEHAVIOR>[_when_<CONDITION>]`、Given/When/Then、`criterion` marker、`tmp_path` の下だけに書く、DuckDB と DuckLake を mock しない)。marker の feature id は `dbt-project`。
- dbt の生成物 (`target/`、`logs/`) を test 中に repo の `transformation/` に書かない。
- `ingestion/` と `uv.lock` は変えない。dbt v2 に上げない。
- profile に secret を書かない。`~/.dbt/` に profile を書かない (`dbt init` には必ず `--skip-profile-setup` を付ける)。
- DuckLake への書き込みが spike で確かめていない形で失敗したら、回避策を選ばずに止め、人間に報告し、`feature_list.json` の `status` を `fail` にして `evidence` に理由を書く。
- `.claude/settings.json` は agent が編集しない。sandbox で止まったら作業を止めて人間に依頼し、Interventions に `permission` として記録する。
- commit message は Conventional Commits にし、末尾に `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` を付ける。

## 事前に確かめたこと (2026-12-05、scratchpad)

- spec の profile と macro で、`dbt debug`、`dbt build` (view + table) が空の lake に成功し、2 回目の build も成功した。
- dlt で fixture を取り込んだ lake にも、`data_path` 付きの profile で `dbt build` が 2 回成功し、bronze の行数は変わらなかった。
- DuckLake は 10 行以下の insert を catalog に inline する (`tests/ingestion/test_money_forward_pipeline.py` の comment)。sample の model は 100 行にする。
- `dbt init dozou --skip-profile-setup` は、`.gitignore` (`target/`、`dbt_packages/`、`logs/`、`.env`)、`README.md`、`dbt_project.yml`、`models/example/` の 3 file、`analyses/`、`macros/`、`seeds/`、`snapshots/`、`tests/` の `.gitkeep` を作り、profile は書かない。

## Review Focus

- `dbtRunner` を 1 つの process で続けて呼ぶと、dbt や dbt-duckdb が前の呼び出しの lake (connection、環境変数) を持ち越すおそれがある。持ち越すと test が別の lake を見る。(Task 1 の `test_writes_to_the_lake_named_by_the_env_on_each_call`)
- `--target-path` と `--log-path` を渡しても、dbt が `transformation/` の下に `target/` や `logs/` を作るおそれがある (partial parse の file など)。(Task 1 の `test_writes_nothing_under_the_project_dir`)
- macro が seed や test など model 以外の node にも規則を当て、primary key の test の名前の解決で落ちるおそれがある。(Task 2 の build の test が primary key の test を含めて通ること)
- `DOZOU_LAKE_DIR` の directory がないと、sqlite が catalog を作れずに失敗するはずである。黙って別の場所に lake を作らないこと。(Task 1 の `test_fails_when_the_lake_dir_is_missing`)
- `tests/transformation/` から `tests/ingestion/money_forward_helpers.py` の `FIXTURES` を import できるか。pytest の `prepend` は、collect した test の directory しか `sys.path` に足さない。(Task 4 の Step 1)

---

### Task 1: dbt project の骨組みと lake への接続 (完了基準 2.1)

**Files:**

- Create: `transformation/` (`dbt init` の出力から `README.md` と `models/example/` を除いたもの)
- Create: `transformation/profiles.yml`
- Modify: `transformation/dbt_project.yml`
- Create: `tests/transformation/conftest.py`
- Test: `tests/transformation/test_dbt_project_build.py`

**Interfaces:**

- Produces (`tests/transformation/conftest.py`):
  - `PROJECT_DIR: Path` — repo の `transformation/`。conftest の先頭に置く。
  - `@dataclass class DbtEnv: project_dir: Path; lake_dir: Path; work_dir: Path` と、method `dbt(self, *args: str) -> dbtRunnerResult`。`dbtRunner().invoke([*args, "--project-dir", project_dir, "--profiles-dir", project_dir, "--target-path", work_dir / "target", "--log-path", work_dir / "logs"])` を呼ぶ (path は `str` にする)。
  - fixture `dbt_env(tmp_path, monkeypatch) -> DbtEnv`: `tmp_path / "lake"` を作り、`DOZOU_LAKE_DIR` をそこに向け、`tmp_path / "cwd"` に `chdir` する。`project_dir=PROJECT_DIR`、`work_dir=tmp_path / "dbt"`。
- Produces (`transformation/profiles.yml`): profile 名 `dozou`、target `local`。中身は spec の「lake への接続」のとおり。`<lake>` は `env_var('DOZOU_LAKE_DIR', env_var('HOME') ~ '/.local/share/dozou')`。

- [ ] **Step 1: 失敗する test を書く**

`test_dbt_project_build.py` に module docstring と `class TestDbtProject` を作り、次を書く。

```python
@pytest.mark.criterion("dbt-project", "2.1")
def test_passes_debug(self, dbt_env):
    # When
    result = dbt_env.dbt("debug")

    # Then
    assert result.success

def test_fails_when_the_lake_dir_is_missing(self, dbt_env, monkeypatch):
    # Given
    missing = dbt_env.lake_dir / "missing"
    monkeypatch.setenv("DOZOU_LAKE_DIR", str(missing))

    # When
    result = dbt_env.dbt("debug")

    # Then
    assert not result.success
    assert not missing.exists()

def test_writes_nothing_under_the_project_dir(self, dbt_env):
    # Given
    before = sorted(p for p in PROJECT_DIR.rglob("*"))

    # When
    dbt_env.dbt("debug")

    # Then
    assert sorted(p for p in PROJECT_DIR.rglob("*")) == before
```

`test_writes_to_the_lake_named_by_the_env_on_each_call` は Task 2 で足す (build が要るため)。

- [ ] **Step 2: test が失敗することを確かめる**

Run: `uv run --frozen pytest tests/transformation -v`
Expected: `test_passes_debug` が FAIL (project がない)。

- [ ] **Step 3: 骨組みを作る**

scratchpad で `uv run --frozen dbt init dozou --skip-profile-setup` を実行し、`~/.dbt/profiles.yml` が増えていないことを確かめてから、`dozou/` の中身 (隠し file を含む) を `transformation/` に移す。`README.md` と `models/example/` を消す。

- [ ] **Step 4: `profiles.yml` と `dbt_project.yml` を書く**

`profiles.yml` は Interfaces のとおり。`dbt_project.yml` は `profile: dozou` にし、`models:` の例の設定 (`example:`) を消して次にする。

```yaml
flags:
  send_anonymous_usage_stats: false

models:
  dozou:
    silver:
      +materialized: view
    gold:
      +materialized: table
    platinum:
      +materialized: table
```

- [ ] **Step 5: test が通ることを確かめる**

Run: `uv run --frozen pytest tests/transformation -v`
Expected: 3 passed。`git status` で `transformation/target/` と `transformation/logs/` が出ない。

- [ ] **Step 6: Commit**

```bash
git add transformation tests/transformation
git commit -m "feat(transformation): add the dbt project connected to the DuckLake"
```

### Task 2: 名前の macro と sample の model (完了基準 2.2、2.3、2.4)

**Files:**

- Create: `transformation/macros/generate_schema_name.sql`、`transformation/macros/generate_alias_name.sql`
- Create: `transformation/models/silver/sample/sample__examples.sql`、`transformation/models/silver/sample/_sample__models.yml`
- Create: `transformation/models/gold/sample/sample__fct_examples.sql`、`transformation/models/gold/sample/_sample__models.yml`
- Delete: `transformation/macros/.gitkeep`
- Test: `tests/transformation/test_dbt_project_build.py`

**Interfaces:**

- Consumes: `DbtEnv.dbt`、`dbt_env` (Task 1)。
- Produces:
  - macro `generate_schema_name(custom_schema_name, node)`: `node.resource_type == 'model'` のとき、`node.fqn` (`['dozou', <層>, <domain>, ..., <model 名>]`) の `<層>` を `{'silver': 'slv', 'gold': 'gld', 'platinum': 'plt'}` で prefix にし、`<prefix>_<domain>` を返す。model 以外の node は dbt の既定の動き (`default__generate_schema_name`) に任せる。
  - macro `generate_alias_name(custom_alias_name, node)`: model のとき、model 名が `<domain>__` (domain は `fqn[2]`) で始まることを確かめ、その後ろを返す。model 以外は既定に任せる。
  - 規則の違反は `exceptions.raise_compiler_error` で止め、message は `dozou naming rule:` で始め、model の path と破った規則を書く。`config(schema=...)`、`config(alias=...)` は許さず、違反として扱う。
  - model `sample__examples` (silver): `range(1, 101)` から `example_id` (1..100) と `label` (`'example ' || example_id`) の 100 行を返す。bronze は読まない。
  - model `sample__fct_examples` (gold): `ref('sample__examples')` の 2 列をそのまま返す。
  - 両方の yml で `example_id` に `unique` と `not_null` を付け、model の description に sample であり最初の本番の model の feature で消すことを書く。
- Produces (test file の先頭の helper):
  - `connect_lake(lake_dir: Path) -> duckdb.DuckDBPyConnection`: `ATTACH 'ducklake:sqlite:<lake_dir>/dozou.sqlite' AS dozou (READ_ONLY)` した connection を返す。
  - `sample_rows(con) -> dict[str, list[tuple]]`: `slv_sample.examples` と `gld_sample.fct_examples` の全行を `example_id` 順に返す。

- [ ] **Step 1: 失敗する test を書く**

`TestDbtProject` に、criterion の付いた test を完了基準の順に足す。

```python
@pytest.mark.criterion("dbt-project", "2.2")
def test_writes_the_sample_models_with_the_naming_rules(self, dbt_env):
    # When
    result = dbt_env.dbt("build")

    # Then
    assert result.success
    assert {r.node.name for r in result.result if r.node.resource_type == "test"}  # pk tests ran
    assert all(r.status in ("success", "pass") for r in result.result)
    with connect_lake(dbt_env.lake_dir) as con:
        tables = con.sql(
            "select table_schema, table_name, table_type from information_schema.tables "
            "where table_catalog = 'dozou' order by 1"
        ).fetchall()
        assert tables == [
            ("gld_sample", "fct_examples", "BASE TABLE"),
            ("slv_sample", "examples", "VIEW"),
        ]
        rows = sample_rows(con)
    assert rows["examples"] == rows["fct_examples"]
    assert len(rows["examples"]) == 100
    assert rows["examples"][0] == (1, "example 1")

@pytest.mark.criterion("dbt-project", "2.3")
def test_writes_the_gold_table_as_parquet_files(self, dbt_env):
    # When
    dbt_env.dbt("build")

    # Then
    with connect_lake(dbt_env.lake_dir) as con:
        files = con.sql(
            "select data_file from ducklake_list_files('dozou', 'fct_examples', schema => 'gld_sample')"
        ).fetchall()
    assert files
    assert all(Path(f).is_relative_to(dbt_env.lake_dir / "dozou.files") and f.endswith(".parquet") for (f,) in files)

@pytest.mark.criterion("dbt-project", "2.4")
def test_changes_nothing_when_built_twice(self, dbt_env):
    # Given
    dbt_env.dbt("build")
    with connect_lake(dbt_env.lake_dir) as con:
        before = sample_rows(con)

    # When
    result = dbt_env.dbt("build")

    # Then
    assert result.success
    with connect_lake(dbt_env.lake_dir) as con:
        assert sample_rows(con) == before
```

marker のない test も足す (Review Focus の 1 行目)。

```python
def test_writes_to_the_lake_named_by_the_env_on_each_call(self, dbt_env, monkeypatch, tmp_path):
    # Given
    other = tmp_path / "other_lake"
    other.mkdir()
    dbt_env.dbt("build")
    monkeypatch.setenv("DOZOU_LAKE_DIR", str(other))

    # When
    result = dbt_env.dbt("build")

    # Then
    assert result.success
    with connect_lake(other) as con:
        assert len(sample_rows(con)["fct_examples"]) == 100
```

`schema` の名前付き引数や `data_file` の列名が DuckDB 1.5.6 の `ducklake_list_files` と違えば、実物に合わせる (確かめることは同じ)。

- [ ] **Step 2: test が失敗することを確かめる**

Run: `uv run --frozen pytest tests/transformation -v`
Expected: 新しい 4 件が FAIL (model がない)。

- [ ] **Step 3: macro と model を書く**

Interfaces のとおり。

- [ ] **Step 4: test が通ることを確かめる**

Run: `uv run --frozen pytest tests/transformation -v`
Expected: 7 passed。`test_writes_to_the_lake_named_by_the_env_on_each_call` が落ちたら、`DbtEnv.dbt` を `subprocess.run(["uv", "run", "--frozen", "dbt", ...], env=...)` に替え、戻り値の型と Interfaces を合わせて直す (spec で許した切り替え)。

- [ ] **Step 5: Commit**

```bash
git add transformation tests/transformation
git commit -m "feat(transformation): name schemas and tables by the dozou rules and add sample models"
```

### Task 3: 規則から外れた model を止める (完了基準 2.6)

**Files:**

- Test: `tests/transformation/test_dbt_project_build.py`

**Interfaces:**

- Consumes: `DbtEnv`、`dbt_env` (Task 1)、macro の message の prefix `dozou naming rule:` (Task 2)。

- [ ] **Step 1: test を書く**

```python
@pytest.mark.criterion("dbt-project", "2.6")
@pytest.mark.parametrize(
    "model_path",
    [
        "models/sample__stray.sql",  # outside any layer directory
        "models/bronze/sample/sample__stray.sql",  # not a layer dbt writes
        "models/silver/sample/stray.sql",  # no <domain>__ prefix
        "models/silver/sample/other__stray.sql",  # prefix names another domain
    ],
)
def test_fails_when_a_model_breaks_the_naming_rules(self, dbt_env, tmp_path, model_path):
    # Given
    project = tmp_path / "project"
    shutil.copytree(PROJECT_DIR, project, ignore=shutil.ignore_patterns("target", "logs"))
    (project / model_path).parent.mkdir(parents=True, exist_ok=True)
    (project / model_path).write_text("select 1 as stray_id\n")
    env = dataclasses.replace(dbt_env, project_dir=project)

    # When
    result = env.dbt("build")

    # Then
    assert not result.success
    assert "dozou naming rule:" in str(result.exception)
```

`result.exception` が `None` で message が node の結果に入る形なら、そちらから取る。`config(schema=...)` を書いた model も違反になることを、case を 1 つ足して確かめる。

- [ ] **Step 2: test を実行する**

Run: `uv run --frozen pytest tests/transformation -v -k naming_rules`
Expected: 5 passed。落ちた case は Task 2 の macro を直す。

- [ ] **Step 3: Commit**

```bash
git add tests/transformation transformation/macros
git commit -m "test(transformation): reject models that break the naming rules"
```

### Task 4: dlt の bronze と同じ catalog を共有する (完了基準 2.5)

**Files:**

- Test: `tests/transformation/test_dbt_project_build.py`

**Interfaces:**

- Consumes: `ingestion.money_forward.run(bucket_url: str, lake_dir: Path, pipelines_dir: Path | None = None) -> dlt.Pipeline`、`FIXTURES` (`tests/ingestion/money_forward_helpers.py`)、`connect_lake` (Task 2)。

- [ ] **Step 1: `FIXTURES` の import を確かめる**

`from tests.ingestion.money_forward_helpers import FIXTURES` (`pythonpath = ["."]` と、`__init__.py` のない namespace package で解決する見込み) が、`uv run --frozen pytest tests/transformation` 単独と `uv run --frozen pytest` 全体の両方で通るかを確かめる。通らなければ、`FIXTURES` を複製せず、人間に相談する (pytest の rules の「同じ定数を複数の file に書かない」)。

- [ ] **Step 2: test を書く**

```python
@pytest.mark.criterion("dbt-project", "2.5")
def test_leaves_bronze_unchanged_when_the_lake_holds_dlt_tables(self, dbt_env, tmp_path):
    # Given
    inbox = tmp_path / "inbox"
    shutil.copytree(FIXTURES, inbox)
    run(inbox.as_uri(), dbt_env.lake_dir, tmp_path / "pipelines")
    with connect_lake(dbt_env.lake_dir) as con:
        before = bronze_rows(con)

    # When
    result = dbt_env.dbt("build")

    # Then
    assert result.success
    with connect_lake(dbt_env.lake_dir) as con:
        assert bronze_rows(con) == before
        assert len(sample_rows(con)["fct_examples"]) == 100
```

`bronze_rows(con) -> dict[str, list[tuple]]` は test file の先頭に置く helper で、`brz_money_forward.transactions` と `asset_snapshots` の業務の列を全行、決まった順に返す (`_dlt_` で始まる列は除く)。

- [ ] **Step 3: test を実行する**

Run: `uv run --frozen pytest tests/transformation -v -k bronze`
Expected: PASS。

- [ ] **Step 4: Commit**

```bash
git add tests/transformation
git commit -m "test(transformation): build next to the bronze tables written by dlt"
```

### Task 5: 文書と完了の記録 (完了基準 1、3、4)

**Files:**

- Modify: `AGENTS.md` (プロジェクト構成の表)
- Modify: `README.md`
- Modify: `feature_list.json`、`claude-progress.md`

- [ ] **Step 1: 文書を更新する**

AGENTS.md の構成表の `ingestion/` の次に `transformation/` の行を足す (役割: dbt project。bronze から silver 以降を作る。実データの lake での実行は人間が行う (README.md))。`tests/` の行に `tests/transformation/` を足す。README.md の「MoneyForward の取り込み」の後に「dbt」の節を足し、spec の「実行方法」の command と、実データの lake では今は `dbt debug` だけを行う理由を書く。

- [ ] **Step 2: 全体を確かめる**

Run: `bash init.sh`
Expected: exit 0。pytest は既存 31 件 + `tests/transformation` の件数が passed。

Run: `uv run --frozen pytest --collect-only -q -m criterion tests/transformation`
Expected: 2.1〜2.6 の各 marker が 1 件以上 (2.6 は parametrize の case 数)。

- [ ] **Step 3: 人間に完了基準 3 を依頼する**

人間に、repo の root で `uv run dbt debug --project-dir transformation --profiles-dir transformation` を実行してもらい、`All checks passed!` を確かめてもらう。agent はこの command を実行しない。

- [ ] **Step 4: 記録して commit する**

`feature_list.json` の `dbt-project` に、各完了基準の command と結果を `evidence` に、`testedAt` に時刻を書き、`status` を `pass` にする (完了基準 3 の人間の確認が済んでから)。`claude-progress.md` に書式どおり session の entry を足す。

```bash
git add AGENTS.md README.md feature_list.json claude-progress.md
git commit -m "docs: record the dbt-project feature"
```

- [ ] **Step 5: push して PR を作る**

`git push -u origin feat/dbt-project` の後、`gh pr create` で PR を作る (`.github/` の template に従う)。
