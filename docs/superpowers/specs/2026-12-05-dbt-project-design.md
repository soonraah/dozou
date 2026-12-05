# dbt project の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-05) |
| 作成日 | 2026-12-05 |
| 規模 | project (1 branch) |
| feature | `dbt-project` |
| 関連文書 | [data-modeling.md](../../references/data-modeling.md) / [naming.md](../../references/naming.md) / [data-pipeline.md](../../references/data-pipeline.md) / [2026-12-02-mf-csv-ingest-design.md](2026-12-02-mf-csv-ingest-design.md) |

## 目的

dozou の medallion architecture (bronze → silver → gold → platinum) を dbt で作るための土台として、dbt project を追加する。
本番の model は今回作らず、sample の model だけを置く (本人の指示、2026-12-05)。

[data-modeling.md](../../references/data-modeling.md) は、silver 以降の table も bronze と同じ DuckLake (`dozou`) に置くと決めたうえで、dbt-duckdb が DuckLake に model を書けるかを「dbt project を作る feature の最初に確かめる」としている。
`dbt debug` は接続を確かめるだけで、書き込めるかは分からない。
書けなければ素の DuckDB に戻すかの判断が要るので、本番の model を書く前に、sample の model を空の lake に実際に書き込んで確かめる (本人が選択、2026-12-05)。

### spike の結果

spec を書く前に、scratchpad で dbt-duckdb 1.11.1 から確かめた (2026-12-05)。

- 下の「lake への接続」の profile と 2 つの macro を使い、`dbt debug` と `dbt build` が成功した。build では、silver の view と gold の table の 2 つの model を作った。
- 同じ lake に `dbt build` を 2 回続けて実行しても成功した。view と table は作り直された。
- 素の DuckDB から `ATTACH` すると、`slv_sample.examples` (VIEW) と `gld_sample.fct_examples` (BASE TABLE) が見え、ほかの schema は作られていなかった。
- 1 行の table は Parquet の file を作らず、catalog に入った (DuckLake の data inlining と思われる)。
- `ingestion.money_forward.run` で fixture を取り込んだ lake (dlt は `storage` を file URI で渡している) に、`data_path` を素の path で渡す profile で `dbt build` を 2 回実行しても成功した。`brz_money_forward.transactions` は 7 行のままだった。`data_path` の表記が dlt と違っても、既存の catalog は開ける。

実装の途中で、spike で確かめていない形 (Parquet に書かれる table など) で DuckLake への書き込みが失敗したら、回避策を自分で選ばずに作業を止める。
状況を人間に報告し、`feature_list.json` の `status` を `fail` にして `evidence` に理由を書く。
素の DuckDB に戻すかは、data-modeling.md の変更を伴うので、人間が決める (私の判断)。

## 目標と非目標

目標は次のとおりである。

- top-level の `transformation/` に dbt project を置き、`dbt debug` が成功する (本人の指示)。
- dbt が DuckLake (`dozou`) に、silver の既定の view と gold の既定の table を書き込めることを、sample の model で確かめる。
- schema 名と table 名が [naming.md](../../references/naming.md) の規則 (`slv_<domain>.<table>`) になるように、`generate_schema_name` と `generate_alias_name` を上書きする。
- 上のことを pytest で確かめ、`bash init.sh` で毎回確かめられるようにする。

次のものは対象にしない。

- 本番の model と、bronze の `sources:` の定義。最初の本番 model の feature で作る。
- dbt の test の書き方の rules (`.claude/rules/` の下に別の file を置く予定、[2026-12-04-pytest-rules-design.md](2026-12-04-pytest-rules-design.md))。
- sqlfluff の設定と、命名の lint ([naming.md](../../references/naming.md) の「未確定のこと」)。
- dbt v2 への移行。`uv.lock` の dbt-core 1.12 のまま使う。
- 定期実行と CI。

反目標 (動いても失敗とみなすこと) は次のとおりである。

- agent や test が、実データの lake (`~/.local/share/dozou/`) に書き込む、または読む。
- lake の場所の指定方法が ingestion と dbt で食い違う。

## 設計

### 構成

```text
transformation/
  .gitignore                                 # dbt init が作る
  analyses/ seeds/ snapshots/ tests/         # dbt init が作る空の directory
  dbt_project.yml
  profiles.yml
  macros/
    generate_schema_name.sql
    generate_alias_name.sql
  models/
    silver/sample/sample__examples.sql       # → dozou.slv_sample.examples (view)
    silver/sample/_sample__models.yml
    gold/sample/sample__fct_examples.sql     # → dozou.gld_sample.fct_examples (table)
    gold/sample/_sample__models.yml
tests/
  transformation/
    conftest.py
    test_dbt_project_build.py
```

- dbt project は `transformation/` に置く ([data-modeling.md](../../references/data-modeling.md) で決定済み)。AGENTS.md のプロジェクト構成の表に `transformation/` の行を足す。
- 骨組みは `dbt init` で作る (本人が選択、2026-12-05)。dbt の version に合った標準の構成と `dbt_project.yml` から始めるためである。手順は次のとおりである。
  1. scratchpad などの一時的な場所で `uv run dbt init dozou --skip-profile-setup` を実行する。引数の名前が project 名と directory 名になるので、project 名を `dozou` にするために `dozou` を渡す。`--skip-profile-setup` を付けないと、対話式で `~/.dbt/profiles.yml` に profile を書くので、必ず付ける。
  2. できた `dozou/` の中身を `transformation/` に移す。
  3. 例の model (`models/example/`) を消し、上の sample の model に置き換える。生成された `README.md` は dbt の一般的な案内なので消す。空の directory (`analyses/`、`seeds/`、`snapshots/`、`tests/`、`macros/`) と `.gitkeep` は残す (私の判断)。
  4. `dbt_project.yml` を、下の「層ごとの既定」などに合わせて編集する。`profile:` は `dozou` にする。
  scratchpad で dbt-core 1.12.7 の `dbt init dozou --skip-profile-setup` を試し、上の file ができ、profile は書かれないことを確かめた (2026-12-05)。
- dbt の生成物 (`target/`、`dbt_packages/`、`logs/`) は、`dbt init` が作る `transformation/.gitignore` で無視する。repo の root の `.gitignore` は変えない。
- dbt-core と dbt-duckdb は `uv.lock` に入っているので、依存関係は変えない。

### lake への接続

`transformation/profiles.yml` に target を 1 つだけ置く。
dbt-duckdb の `attach` で DuckLake を `dozou` として開き、`database: dozou` で model の書き込み先にする。

```yaml
dozou:
  target: local
  outputs:
    local:
      type: duckdb
      path: ":memory:"
      database: dozou
      attach:
        - path: "ducklake:sqlite:<lake>/dozou.sqlite"
          alias: dozou
          options:
            data_path: "<lake>/dozou.files/"
```

- `<lake>` は、ingestion と同じ環境変数 `DOZOU_LAKE_DIR` から読み、未設定なら `~/.local/share/dozou` にする (本人が選択、2026-12-05)。jinja では `env_var('DOZOU_LAKE_DIR', env_var('HOME') ~ '/.local/share/dozou')` の形になる。`~` は展開されないので `HOME` から組み立てる。
- dbt の `--vars` で切り替える案は採らない (本人が選択、2026-12-05)。scratchpad で、`--vars` の値は `profiles.yml` の `var()` に届き、`dbt_project.yml` の `vars:` は届かないことを確かめた。使えるが、lake の場所の指定方法が ingestion (環境変数) と 2 通りになり、tmp の lake で取り込みから変換まで試すときに両方に同じ path を書くことになるため採らない。
- target を `dev` と `prod` に分ける案も採らない。lake の場所の決め方が 2 通りになり、test から一時的な lake を指すにも結局環境変数が要るためである。
- `data_path` は ingestion (`ingestion/money_forward.py` の `lake_destination`) と同じ `dozou.files/` にする。dlt が作った catalog を dbt が開く場合と、dbt が先に空の catalog を作る場合のどちらでも、data file の置き場が同じになるようにするためである。dlt は file URI で、profile は素の path で渡すが、spike で両立を確かめた。`ingestion/` は変えない。
- profile に secret は書かない。local の DuckLake には認証がない。
- agent は `DOZOU_LAKE_DIR` を `tmp/` か scratchpad の下に向けて実行する。指定を忘れると実データの lake を開くので、test では必ず `tmp_path` を指定する。

dbt は current directory の `profiles.yml` を探すので、`transformation/` で実行すれば `--profiles-dir` は要らない。
repo の root から実行するときは `--project-dir transformation --profiles-dir transformation` を付ける。

### schema と table の名前

[naming.md](../../references/naming.md) の規則にそろえるため、2 つの macro を上書きする。

- `generate_schema_name`: model の path (`models/<層>/<domain>/`) から schema 名を決める。層の directory 名 `silver`、`gold`、`platinum` を prefix `slv_`、`gld_`、`plt_` に対応づけ、`<prefix>_<domain>` を返す (例: `models/silver/sample/` → `slv_sample`)。profile の schema (`main`) は連結しない。
- `generate_alias_name`: model 名から先頭の `<domain>__` を落として table 名にする (`sample__fct_examples` → `fct_examples`)。

schema を model の path から決めるのは私の判断である。
`dbt_project.yml` で directory ごとに `+schema` を書く方法は、domain を足すたびに設定を書く必要があり、書き忘れた model だけ規則から外れる。
naming.md が alias を macro で決める理由と同じである。

規則から外れた model は、黙って既定の名前で書かず、compile で失敗させる。
対象は、`models/<層>/<domain>/` の下にない model、層の directory 名が上の 3 つでない model、model 名が `<domain>__` で始まらないか `<domain>` が directory の domain と違う model である。
`config(schema=...)` や `config(alias=...)` を明示した model を許すかは、builder に任せる (許すなら、その値を使う)。

### 層ごとの既定

`dbt_project.yml` で、層の directory ごとに materialization の既定を決める ([data-modeling.md](../../references/data-modeling.md) の表)。

| directory | materialization |
|---|---|
| `models/silver/` | view |
| `models/gold/` | table |
| `models/platinum/` | table |

dbt の anonymous usage stats は `dbt_project.yml` の `flags: send_anonymous_usage_stats: false` で止める。
dlt の telemetry を止めているのと同じ扱いである。

### sample の model

sample の domain は `sample` とし、最初の本番の model を作る feature で削除する。

- `sample__examples` (silver、view): 定数の行を返す。bronze は読まない。
- `sample__fct_examples` (gold、table): `ref('sample__examples')` を読む。

gold の table は、DuckLake の data inlining の上限を超える行数を持たせ、data が Parquet として `dozou.files/` の下に書かれるようにする。
scratchpad の spike では、1 行の table は Parquet を作らず catalog に入った。
本番の table は Parquet に書かれるので、その経路を確かめるためである。
行数は builder が決める (例: `range()` で生成する)。

各 model の primary key には、[data-modeling.md](../../references/data-modeling.md) の既定どおり `unique` と `not_null` を付ける。
`dbt build` がこれらの test も実行することを確かめるためである。

### 実行方法

人間は、実データの lake に対して repo の root から次のように実行する。

```bash
uv run dbt debug --project-dir transformation --profiles-dir transformation
```

sample の model を実データの lake に `build` すると、`slv_sample` と `gld_sample` の schema が実データの lake に残る。
そのため、人間が実データの lake で行うのは `dbt debug` だけにする。
`build` は、最初の本番の model の feature で行う。
README.md に、この実行方法を書く。

### test

`tests/transformation/test_dbt_project_build.py` に置き、[.claude/rules/pytest.md](../../../.claude/rules/pytest.md) に従う。

- dbt は `dbt.cli.main.dbtRunner` で呼ぶ。subprocess より速く、結果を Python で受け取れる。ただし、1 つの process の中で test ごとに `DOZOU_LAKE_DIR` を変えるので、dbt や dbt-duckdb が process 全体で状態 (connection、環境変数の cache) を持ち越し、前の test の lake を開くおそれがある。実装の最初に、2 つの別の lake に続けて build し、それぞれに書かれることを確かめる。持ち越すなら、`uv run dbt` の subprocess に替えてよい (私の判断)。
- 各 test は `tmp_path` の下に lake を作り、`DOZOU_LAKE_DIR` を monkeypatch で向ける。
- dbt の生成物 (`target/`、`logs/`) も `tmp_path` の下に書かせ、repo の `transformation/` に書かない (`--target-path`、`DBT_LOG_PATH` など)。
- 書き込んだ結果は、dbt を使わずに素の DuckDB から `ATTACH 'ducklake:sqlite:<catalog>' AS dozou` で開いて確かめる。
- DuckDB と DuckLake は mock しない。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる (pytest を含む)。
2. pytest で、`tmp_path` の lake に対して次を確かめる。
   1. `dbt debug` が成功する。
   2. 空の lake に `dbt build` すると成功し、素の DuckDB から見て `dozou.slv_sample.examples` が view、`dozou.gld_sample.fct_examples` が table として存在し、期待した行を返す。`dozou` の catalog に、ほかの schema (`main_slv_sample` など) は作られない。primary key の test が実行されて通る。
   3. `dozou.gld_sample.fct_examples` の data が、Parquet の file として lake の `dozou.files/` の下に書かれている。
   4. `dbt build` を 2 回実行しても成功し、2 つの model の行数と値が変わらない。
   5. MoneyForward の fixture を `ingestion/money_forward.py` の `run` で取り込んだ lake に `dbt build` すると成功し、`brz_money_forward` の 2 つの table の行数が build の前後で変わらない。dlt と dbt が同じ catalog を共有できることを確かめる。
   6. 規則から外れた model (層の directory の外に置いた model、`<domain>__` で始まらない model) を置いた project では、`dbt build` が名前の規則の違反を示す message で失敗する。test の中で project を `tmp_path` に複製して model を足す。
3. 人間が、実データの lake に対して `uv run dbt debug --project-dir transformation --profiles-dir transformation` を実行し、成功する (人間が確認)。
4. AGENTS.md の構成表に `transformation/` の行があり、README.md に dbt の実行方法がある。

## 未確定のこと

- DuckLake の data inlining の上限の値。完了基準 2.3 の行数を決めるときに確かめる。
- 実データの lake の catalog を、dbt の build 中に DuckDB UI から開けるか。可視化の feature で確かめる。
- [data-pipeline.md](../../references/data-pipeline.md) の「未確定のこと」にある、dbt-duckdb が DuckLake の table を作り直す途中で失敗したときの状態。今回は確かめない。

## builder に任せること

- macro の細部 (error message の文面、`config(schema=...)` の扱い)。
- sample の model の列と行の中身。
- test の helper と conftest の構成、dbt の生成物を `tmp_path` に向ける方法。
