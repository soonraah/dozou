# dbt-osmosis の導入の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-06) |
| 作成日 | 2026-12-06 |
| 規模 | 1 branch |
| feature | `dbt-osmosis` |
| 関連文書 | [Issue #18](https://github.com/soonraah/dozou/issues/18) / [dbt-osmosis](https://github.com/z3z1ma/dbt-osmosis) / [data-modeling.md](../../references/data-modeling.md) / [2026-12-05-fixture-bronze-loader-design.md](2026-12-05-fixture-bronze-loader-design.md) |

## 目的

dbt の YAML (source と model) に、すべての column を `data_type` と一緒に載せ、その状態を pre-commit で保つ (Issue #18)。
YAML は、人と agent が読む data の辞書にする。data test を足すときの土台にもなる (本人、2026-12-06)。

## 目標と非目標

目標は次のとおりである。

- dbt-osmosis を dev の依存に入れ、`uv.lock` で固定する。
- source と model の YAML に、すべての column を `data_type` 付きで載せる。
- silver と gold の model と column に、日本語の description を書く。bronze (source) の column の description は任意にする (本人、2026-12-06)。
- pre-commit の hook で、YAML が model と食い違っているとき、silver と gold の description が空のときに commit を止める。
- YAML を model に合わせて直す手順を README に書く。

次のものは対象にしない。

- bronze の column の description を書くこと。source と table の description は今のまま残す。
- dbt の model contract (`contract: enforced`) を有効にすること。`data_type` は辞書として書くだけにする。
- 新しい data test を足すこと。
- `init.sh` の step 6 (dbt unit test) の lake の作り方を変えること。
- dbt-osmosis の LLM の機能 (`nl`、`generate`) と workbench。

反目標は次のとおりである。

- hook が実データの lake (`~/.local/share/dozou/`) を開く。
- hook が終わった後に、使い捨ての lake が `tmp/` に残る。
- hook が unit test の YAML (`_<unit>__unit_tests.yml`) を書き換える。
- model を変えても YAML を直し忘れたまま、check が通る。

## Approaches

dbt-osmosis は、column の一覧を warehouse から読むか、`--catalog-path` で `catalog.json` から読む。
`yaml refactor --check` が確かめるのは column と `data_type` だけで、description が空でも通る。

- **A. hook の中で使い捨ての lake を作る (採用)**: `tmp/` に lake を作り、fixture の bronze を load し、`dbt run --empty` してから dbt-osmosis で check する。model から直に column を読むので正確である。代わりに、該当する file を変えた commit は数十秒遅くなる。
- B. `catalog.json` を commit し、`--catalog-path` で読む: lake が要らず速い。しかし `catalog.json` を作り直し忘れると check が通り、辞書を正しく保つという目的に反する。
- C. check を pytest に置く: pre-commit で check したいという依頼と違う。

本人が A を選んだ (2026-12-06)。

## 設計

### 依存と設定

- `dbt-osmosis` を `pyproject.toml` の `[dependency-groups] dev` に足す。adapter は既存の `dbt-duckdb` を使い、extra は付けない (私の判断)。dbt-osmosis は dbt-core 1.8 から 1.12 を CI で確かめている。
- `dbt_project.yml` に、dbt-osmosis が YAML を置く path の規則を書き、今の file 名を保つ (私の判断)。
  - model: `models:` の下に `+dbt-osmosis: "_{parent}__models.yml"`。`{parent}` は model の SQL がある directory 名 (`money_forward`、`sample`) である。当初は `{node.fqn[-2]}` としたが、Python の `str.format` は負の index を使えず `TypeError` になった (実装時、2026-12-06)。
  - source: `vars: dbt-osmosis: sources: money_forward: "bronze/money_forward/_money_forward__sources.yml"`。
- dbt-osmosis の option は、`dbt_project.yml` か script の引数で次のようにする (私の判断)。
  - `data_type` を書く (`--skip-add-data-types` を付けない)。
  - 空の description を YAML に書かない (`--no-scaffold-empty-configs`)。
  - `meta` に progenitor を足さない。
  - 上流の description の継承は既定のまま (子に description があれば上書きしない)。bronze の description は空なので、実際に引き継ぐものはほぼない。
- `data_type` の大文字・小文字は builder に任せる。DuckDB が返す形 (`VARCHAR` など) をそのまま書くか、`--output-to-lower` で小文字にするかを決め、全 YAML でそろえる。

### script

`transformation/scripts/dbt_yaml.sh` を置く (私の判断)。
mode を引数で選ぶ。

- `check`: YAML を書き換えずに確かめる。pre-commit の hook が呼ぶ。
- `apply`: YAML を model に合わせて書き換える。人や agent が model を変えたときに手で呼ぶ。

どちらの mode も次の順に動く。

1. `tmp/` の下に `mktemp -d` で lake を作り、`DOZOU_LAKE_DIR` に指定する。`trap` で終了時に消す (`init.sh` の step 6 と同じ)。
2. `tests/transformation/load_fixture_bronze.py` で fixture の bronze を load する。
3. `dbt run --empty` で全 model を 0 行で作る。
4. `check` なら `dbt-osmosis yaml refactor --check --dry-run`、`apply` なら `dbt-osmosis yaml refactor --auto-apply` を実行する。
5. `check` のときだけ、silver と gold の model と column の description が空でないかを確かめる。空のものがあれば、model と column の名前を出して exit 1 にする。

dbt-osmosis が、`:memory:` の DuckDB に attach した DuckLake の relation から column を読めないときは、4 の前に使い捨ての lake から `dbt docs generate` で `catalog.json` を作り、`--catalog-path` で渡す (私の判断)。
この `catalog.json` は `target/` に毎回作り直し、commit しない。model から column を読むことに変わりはないので、案 A の範囲に入る。
実装時 (2026-12-06) に、dbt-osmosis は attach した DuckLake から column を読めたので、この代わりの手順は使っていない。

5 の実装 (dbt-osmosis の `analyze docs` を使うか、`target/manifest.json` を読む小さな Python を書くか) は builder に任せる。
bronze の source と、`sample` の model を含む silver と gold のすべてが対象になる。

### pre-commit の hook

`.pre-commit-config.yaml` の `repo: local` に hook を 1 つ足す。

- `entry` は `bash transformation/scripts/dbt_yaml.sh check`、`language: system`、`pass_filenames: false`、`require_serial: true` とする。
- `files` で、次の path の file が変わったときだけ動かす: `transformation/`、`ingestion/`、`tests/fixtures/`、`tests/transformation/load_fixture_bronze.py`、`tests/ingestion/money_forward_helpers.py`、`pyproject.toml`、`uv.lock`。bronze の column は fixture と `ingestion/` で決まり、`data_type` の表記と書式は dbt と dbt-osmosis の version で変わり得るためである (依存と helper は branch の review で足した)。
- `init.sh` の step 4 (`pre-commit run --all-files`) でもこの hook が動く。

### YAML の中身

- source の YAML には、dlt が足す `_dlt_load_id` と `_dlt_id` を含め、bronze のすべての column を載せる。
- source の column の型と column の集合は、fixture から load した bronze で決まる。fixture は実データの export と同じ列構成なので、実データとずれない見込みである。
- silver と gold の column の description は、[data-modeling.md](../../references/data-modeling.md) の「description の言語」に従って書く。既存の description は変えない。
- unit test の YAML は dbt-osmosis の対象外で、書き換えない。
- dbt-osmosis が書き直した YAML の書式 (comment、複数行の description の書き方、key と column の並び) を正とする (本人、2026-12-06)。書式を整える処理は dbt-osmosis の外に置かない。書き直しで消える comment の内容は、source の description か `dbt_project.yml` の comment に移す。

### 文書

- README.md の dbt の節に、`dbt_yaml.sh apply` で YAML を直す手順と、hook が何を確かめるかを書く。
- `docs/references/data-modeling.md` に、YAML に全 column を `data_type` 付きで載せ、silver 以降は description を必須にする規則を書く。

## 完了基準

1. `bash init.sh` が exit 0 で終わり、step 4 の出力で dbt-osmosis の hook が `Passed` になる。
2. source と silver と gold の YAML に、model (source の table) のすべての column が `data_type` 付きで載っている。silver と gold の model と column の description はすべて空でない。
3. 次の変更を 1 つずつ加えると、hook (`pre-commit run --all-files` の該当 hook) が exit 0 以外で終わる。確かめた後に元に戻す。
   1. model の SQL に column を 1 つ足し、YAML は変えない。
   2. YAML から column を 1 つ消す。
   3. silver の column の description を 1 つ消す。
4. hook が終わった後 (通った場合も落ちた場合も)、`tmp/` の下に hook の lake が残っていない。hook は `DOZOU_LAKE_DIR` を `tmp/` の下に向けて動く。
5. 3.1 の状態で `dbt_yaml.sh apply` を実行すると、YAML に足した column が `data_type` 付きで載る。unit test の YAML は変わらない。
6. `transformation/` などの対象の path の外の file だけを変えたとき (`pre-commit run --files README.md`)、hook は `Skipped` になる。
7. README.md と `docs/references/data-modeling.md` に、上の「文書」の内容を書いている。

## builder に任せること

- dbt-osmosis の version と、既存の依存 (`sqlglot` など) との解決。
- `data_type` の大文字・小文字。
- description の check の実装。
- silver と gold の各 column の description の文面。
