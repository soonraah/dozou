# MoneyForward の silver の model の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-05) |
| 作成日 | 2026-12-05 |
| 規模 | 小さな変更 (1 branch) |
| feature | `mf-silver` |
| 関連文書 | [data-modeling.md](../../references/data-modeling.md) / [naming.md](../../references/naming.md) / [2026-12-02-mf-csv-ingest-design.md](2026-12-02-mf-csv-ingest-design.md) / [2026-12-05-dbt-project-design.md](2026-12-05-dbt-project-design.md) / [2026-12-05-dbt-unit-tests-design.md](2026-12-05-dbt-unit-tests-design.md) |

## 目的

personal-data-platform の戦略テストの 1 本目 (MoneyForward → bronze → 軽い model → 可視化 1 枚) のうち、bronze の次の silver を作る (本人の指示、2026-12-05)。
`brz_money_forward` の 2 つの table を、dbt で `slv_finance` の 2 つの view にする。

あわせて、前の feature で残した課題のうち、silver の model を `source()` で bronze に向けると表に出るものを片づける ([claude-progress.md](../../../claude-progress.md) の dbt-unit-tests の Issues)。

## 目標と非目標

目標は次のとおりである。

- `slv_finance.transactions` と `slv_finance.asset_snapshots` を作る。
- bronze を dbt の `sources:` で定義する。
- `init.sh` の step 6 (dbt の unit test) と pytest の dbt の test が、bronze のある lake で動くようにする。
- 資産推移の行に、その月の最新の行かを示す列を足し、unit test で確かめる。
- 本人が実データの lake で silver を build できるようにする。

次のものは対象にしない。

- gold (`dim_*`、`fct_*`) と可視化。次の feature で行う。
- 振替を除く、月末の行に絞るといった行の絞り込み。data-modeling.md のとおり gold で行う。
- 分類 (`major_category`、`minor_category`) の名寄せ。
- 資産推移を long の形 (1 行 = 1 日 × 1 種類) に変えること。
- sample の model と unit test の削除。下の「sample の model」を参照。

反目標は次のとおりである。

- test や `init.sh` が実データの lake (`~/.local/share/dozou/`) を開く。
- silver で行を捨てる、または bronze の行と数が合わなくなる。
- bronze の列の定義が、ingestion 以外の場所にもう 1 つ書かれる。

## Approaches

silver の model は `source()` で bronze を読むので、test で使う使い捨ての lake に bronze の table が要る。
これをどう用意するかで、2 つの方法を比べた。

- **A. fixture の CSV を ingestion の pipeline で取り込んでから dbt を実行する (採用)**: `ingestion/money_forward.py` の `run(bucket_url, lake_dir, pipelines_dir)` を、`tests/fixtures/money_forward/` と使い捨ての lake に向けて呼ぶ。bronze の型と列が本番と同じになり、fixture の実際の行で silver を確かめられる。代わりに、`init.sh` の step 6 が ingestion に依存し、少し遅くなる。
- B. bronze の空の table を DDL で作ってから dbt を実行する: 速く、ingestion に依存しない。ただし bronze の列の定義が dbt の側にもう 1 つでき、ingestion で列を変えたときの食い違いに気づけない。pytest で行を入れる別の手段も要る。

本人が A を選んだ (2026-12-05)。

## 設計

### file の置き場所

```text
transformation/models/
  bronze/money_forward/
    _money_forward__sources.yml          # sources: money_forward (追加)
  silver/finance/
    finance__transactions.sql            # 追加
    finance__asset_snapshots.sql         # 追加
    _finance__models.yml                 # 説明と data test (追加)
    _finance__unit_tests.yml             # unit test (追加)
```

- `sources:` は、bronze の schema と 1 対 1 に対応させるため (data-modeling.md)、`models/bronze/<source>/` に置く (私の判断)。命名の macro が拒むのは bronze の下の model だけで、source の定義は拒まない。拒まれた場合は builder が置き場所を決め、spec を直す。
- source 名は `money_forward`、`database` は `dozou`、`schema` は `brz_money_forward`、table は `transactions` と `asset_snapshots` とする。

### `slv_finance.transactions`

1 行 = 家計簿の明細 1 件。bronze の行をそのまま並べ、行を捨てない。

| bronze の列 | silver の列 | 型 |
|---|---|---|
| `id` | `transaction_id` | text (primary key) |
| `date` | `transaction_date` | date |
| `description` | `description` | text |
| `amount_yen` | `amount_jpy` | bigint |
| `financial_institution` | `financial_institution` | text |
| `major_category` | `major_category` | text |
| `minor_category` | `minor_category` | text |
| `memo` | `memo` | text |
| `is_transfer` | `is_transfer` | bool |
| `is_calculation_target` | `is_calculation_target` | bool |

- 次の列は silver に持ち込まない: `_dlt_load_id`、`_dlt_id`、`_source_file_name` (data-modeling.md)、`source_month` (私の判断)。`source_month` は ingestion の merge key で、file 名から作る出所の列であり、`transaction_date` の月と同じ値になるためである。
- `amount_jpy` の符号は bronze のまま変えない。支出は負、収入は正である。これを column の description に書く (naming.md)。
- 列の並びは builder に任せる。

### `slv_finance.asset_snapshots`

1 行 = 1 日の資産の残高。bronze と同じ wide の形 (資産の種類ごとに列) のままにし、行を捨てない。

| bronze の列 | silver の列 | 型 |
|---|---|---|
| `date` | `snapshot_date` | date (primary key) |
| `total_yen` | `total_jpy` | bigint |
| `cash_and_deposits_yen` | `cash_and_deposits_jpy` | bigint |
| `stocks_yen` | `stocks_jpy` | bigint |
| `investment_trusts_yen` | `investment_trusts_jpy` | bigint |
| `bonds_yen` | `bonds_jpy` | bigint |
| `crypto_yen` | `crypto_jpy` | bigint |
| `pension_yen` | `pension_jpy` | bigint |
| `points_yen` | `points_jpy` | bigint |
| (計算) | `is_latest_in_month` | bool |

- wide の形を保つのは、粒度を source に近いまま保つ方針 (data-modeling.md) のためである (私の判断)。
- `total_jpy` には `sum_` の prefix を付けない (私の判断)。naming.md の集計の prefix は行をまたいで集計した値のためのもので、`total` は同じ行の内訳の和だからである。bronze の `total_yen` の名前もそのまま引き継ぐ。
- `_dlt_load_id`、`_dlt_id`、`_source_file_name` は持ち込まない。

#### `is_latest_in_month`

その行が、同じ暦の月の中で `snapshot_date` が最大の行なら true、それ以外は false にする (本人が選択、2026-12-05)。

- 過去の月では、MoneyForward が残す月末の行が true になる。
- 当月 (月末の行がまだない月) では、export した中で最新の日の行が true になる。gold で月ごとの資産推移を描くと、当月はこの暫定の値で描かれる。
- 次の export で当月の新しい行が入ると、true になる行が移る。silver は view なので、bronze を取り込み直せば dbt を実行し直さなくても反映される。
- 暦の月末日だけを true にする案は採らなかった。月に 1 回 export する運用では、可視化がいつも 1 か月遅れになるためである。

### test

#### dbt の data test

data-modeling.md の既定に従い、両方の model の primary key (`transaction_id`、`snapshot_date`) に `unique` と `not_null` を付ける。

#### dbt の unit test

`_finance__unit_tests.yml` に、`finance__asset_snapshots` の unit test を置く。
名前と書き方は dbt-unit-tests の spec の型 (`<model>__<振る舞い>`、inline の dict、要る列だけ) に従う。
入力には、少なくとも次の 3 つの場合を含める。

- 1 か月に複数の行がある月 (最新の行だけが true になる)。
- 1 か月に 1 行だけの月 (その行が true になる)。
- 年をまたぐ 2 つの月 (12 月と翌年 1 月を別の月として扱う)。

`transactions` は列名の変更だけで条件分岐を含まないので、unit test を置かない。pytest の build の test で確かめる。

#### `init.sh` の step 6

使い捨ての lake を作った後、`dbt run --empty` の前に、fixture の CSV をその lake の bronze に取り込む。
取り込みは `ingestion/money_forward.py` の `run()` を `uv run --frozen python -c ...` などで呼ぶ (書き方は builder に任せる)。
dlt の pipeline の作業 directory (`pipelines_dir`) も使い捨ての lake の下に置き、`~/.dlt/` などの共有の場所に残さない。
終わったら、成功しても失敗しても lake ごと消す (今の `trap` のまま)。

#### pytest

`tests/transformation/` に、fixture の bronze を取り込んだ lake で `dbt build` を実行し、`slv_finance` を素の DuckDB で確かめる test を足す。
file 名と helper の置き方は `.claude/rules/pytest.md` に従う。

### 既存の test の変更 (本人の承認が要る)

silver の model は bronze がないと build できない。
今の `tests/transformation/test_dbt_project_build.py` の build の test (dbt-project の完了基準 2.2〜2.5 と、marker のない build の test) は、空の lake で `dbt build` を実行しているので、この feature の後は失敗する。
そこで、次のように変える。

- build を実行する test は、Given で fixture の bronze を lake に取り込んでから build する。
- 2.2 (`test_writes_the_sample_models_with_the_naming_rules`) の schema と table の期待値に、`brz_money_forward` と `slv_finance` の分を足す。
- 2.5 (`test_leaves_bronze_unchanged_when_the_lake_holds_dlt_tables`) は今も bronze を取り込んでいるので、取り込み方を上と共通にするだけにする。
- 2.6 (名前の規則の違反) は parse で失敗して lake が空のままであることを確かめているので、bronze を取り込まない。

確かめていることは変えず、前提 (Given) と、増えた schema の期待値だけを変える。
この変更は、この spec の承認で本人の承認とする。

### sample の model

sample の model (`slv_sample.examples`、`gld_sample.fct_examples`) と unit test は、この feature では消さない (私の判断)。
gold の table が parquet で書かれることを確かめる dbt-project の完了基準 2.3 と、dbt-unit-tests の unit test は、sample の gold の model を使っている。
silver の model は view なので、sample を消すとこれらの代わりになる model がない。
sample は、最初の本番の gold の model を作る feature で消し、これらの test をその model に付け替える。

### 実データの lake での実行

本人が次の command で、実データの lake の silver を build する。sample の model は選ばない。

```bash
uv run dbt build --select silver.finance --project-dir transformation --profiles-dir transformation
```

- この command は unit test も実行する。unit test は mock の行で動き、親の table (bronze) があれば足りる。実データの lake には bronze があるので、unit test を除外する設定は置かない (私の判断)。前の feature の Issues の 3 点目は、これで閉じる。
- README.md の dbt の節に、この command と、取り込みの後に実行することを書く。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる。step 6 で、`finance__asset_snapshots` の unit test が PASS する。成功した後に、`tmp/` に使い捨ての lake が残らない。
2. pytest で、fixture の bronze を取り込んだ lake に `dbt build` を実行し、次を確かめる。
   1. build が成功し、`slv_finance` に `transactions` と `asset_snapshots` が VIEW として作られる。列名と型が上の表のとおりで、`_dlt_load_id`、`_dlt_id`、`_source_file_name`、`source_month` を含まない。
   2. 2 つの view の行数が、bronze の対応する table の行数と一致する。bronze の各行の値が、列名を変えた silver の列にそのまま入っている (`amount_jpy` の符号を含む)。
   3. `is_latest_in_month` が true の行は、fixture のある月ごとにちょうど 1 行で、その月の最大の `snapshot_date` の行である (fixture では 2025-12-31、2026-01-31、2026-02-28、2026-03-03)。
   4. 2 回 build しても、silver の行と値が変わらず、bronze の行と値も変わらない。
   5. primary key の `unique` と `not_null` の data test が実行され、pass する。
3. unit test の期待値を 1 か所壊すと、step 6 が exit 1 で失敗する (確かめた後に戻す)。失敗した後も、`tmp/` に使い捨ての lake が残らない。
4. 既存の `tests/transformation/test_dbt_project_build.py` の test が、上の「既存の test の変更」の範囲の変更だけで pass する。
5. 本人が実データの lake で上の command を実行し、成功する。`slv_finance` の 2 つの view の行数が、`brz_money_forward` の対応する table の行数と一致する (人間が確認)。
6. README.md に、実データの lake で silver を build する command がある。

## 未確定のこと

- `source()` を `database: dozou` で書いたときに、dbt-duckdb が DuckLake の table を正しく引けるか。実装の最初に確かめ、引けない場合は builder が書き方を変える。
- step 6 で ingestion を呼ぶことで、`init.sh` がどれだけ遅くなるか。

## builder に任せること

- model の SQL の書き方 (CTE の分け方、列の並び)。
- unit test の具体的な行と名前。
- step 6 で `run()` を呼ぶ書き方。
- pytest の test の名前と helper。fixture の bronze を取り込む helper は、`tests/transformation/` の共通の module か `conftest.py` に置く。
