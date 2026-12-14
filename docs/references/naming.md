# 命名の方針

| 項目 | 内容 |
|---|---|
| ステータス | 暫定 (戦略テストの期間) |
| 作成日 | 2026-12-05 |
| 最終更新日 | 2026-12-15 |
| 適用範囲 | dozou の DuckLake (`dozou`) に置く、すべての schema、table、column と dbt の model |
| 関連文書 | [data-modeling.md](data-modeling.md) / [2026-12-02-mf-csv-ingest-design.md](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) |

## この文書の位置づけ

dozou の schema、table、column と dbt の model に、どんな名前を付けるかを決める。
dlt の pipeline や dbt の model を書く agent と人間は、この文書に従う。

各層に何を置くかは [data-modeling.md](data-modeling.md) で決める。
この文書は、そこで決めた層と table に付ける名前だけを扱う。

ステータスの意味と更新の手順は、data-modeling.md と同じである。
規則を変える PR では、merge の前に最終更新日を更新する。

## 共通の規則

- 名前は英語の snake_case で書く。
- 元データの列名が日本語でも、bronze で英語の名前に対応づける。

## schema の命名

DuckDB の schema 名は `<層の prefix>_<単位>` とし、prefix で層を示す。

- prefix は `brz_` (bronze)、`slv_` (silver)、`gld_` (gold)、`plt_` (platinum) の 4 つに限る。
- `<単位>` は、bronze と silver では source の名前 (`money_forward`)、gold と platinum では domain の名前 (`finance`) である。silver の `<単位>` は、bronze の schema と dbt の `source()` の名前にそろえる。
- domain をまたぐ table を置く schema の `<単位>` は `common` とする (`gld_common`、`plt_common`)。

dbt は、既定では profile の schema と model の schema を連結した名前 (`main_slv_money_forward` など) を作る。
上の名前にそろえるため、dbt project では `generate_schema_name` macro を上書きする。

## model 名と table 名

silver、gold、platinum の dbt の model 名は `<単位>__<table 名>` とする。
`<単位>` は schema と同じく、silver では source、gold と platinum では domain である (`money_forward__transactions`、`finance__fct_transactions`)。
DuckDB の table 名は、model 名から先頭の `<単位>__` を落としたものにする (`slv_money_forward.transactions`、`gld_finance.fct_transactions`)。

model 名に単位を入れるのは、dbt の model 名が project 全体で一意でなければならないためである。
単位が違えば同じ table 名 (`transactions`、`dim_category` など) を使える。
table 名から単位を落とすのは、schema 名にすでに単位が入っており、完全な名前 (`dozou.slv_money_forward.money_forward__transactions`) で単位が二重になるためである。

この変換は、dbt project で `generate_alias_name` macro を上書きして行う。
model ごとに `alias` を書く方法は、書き忘れた model だけ名前の規則から外れるので採らない。
そのため、model の file 名と DuckDB の table 名は一致しない。
table から model の file を探すときは、`<単位>__<table 名>.sql` を探す。

層ごとの table 名は次のとおりである。

| 層 | table 名 | 例 |
|---|---|---|
| bronze | source の中の種類の名前 | `brz_money_forward.transactions` |
| silver | source の entity の名前 (複数形) | `slv_money_forward.transactions`、`slv_money_forward.asset_snapshots` |
| gold の dim | `dim_<entity>` (単数形) | `gld_finance.dim_category`、`gld_common.dim_date` |
| gold の fact | `fct_<業務の出来事>` (複数形) | `gld_finance.fct_transactions`、`gld_finance.fct_asset_snapshots` |
| platinum | 用途を表す名詞句 | `plt_finance.monthly_expenses_by_category` |

bronze の table 名は、dlt の pipeline の spec で決める。

### silver は source ごとに分け、統合は gold で行う

silver の model は 1 つの source だけを読み、schema `slv_<source>` に置く。
同じ entity を表す 2 つ目の source を取り込んだら、その source の `slv_<source>` を足し、gold の dim と fact で union や名寄せをする ([data-modeling.md](data-modeling.md))。
silver の table 名は entity の名前にし、source を入れない。schema 名にすでに source が入っているためである。
2 つの source の同じ entity は、同じ table 名 (`slv_<source_a>.transactions`、`slv_<source_b>.transactions`) になる。

## column の命名

### bronze の column

bronze の column 名は、元データの列を英語の snake_case に対応づけたものにする。
対応は、source ごとに ingestion の spec で決める ([mf-csv-ingest の spec](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md))。
bronze は元データの意味を変えずに取り込む層なので、下の silver 以降の規則に合わせて名前を変えない。
例えば、MoneyForward の明細の `id`、`date`、`amount_yen` は、bronze ではこの名前のままにし、silver で `transaction_id`、`transaction_date`、`amount_jpy` に変える。

取り込むときに足した管理の列と出所の列は、`_` で始める (dlt の `_dlt_load_id`、`_dlt_id`、`_source_file_name`)。
これらの列は silver に持ち込まない ([data-modeling.md](data-modeling.md))。

### key の column

- silver の key は `<entity>_id` とする (`transaction_id`)。bronze の `id` は silver でこの名前に変える。
- gold の dim の surrogate key は `<entity>_key` とする (`category_key`)。
- fact から dim を参照する column は、参照先の dim の surrogate key と同じ名前にする (`fct_transactions.category_key` → `dim_category.category_key`)。

`id` や `key` だけにしないのは、join した結果で同じ名前の column がぶつかり、毎回 alias が要るためである。
fact と dim で同じ名前にすると、join の条件と dbt の `relationships` test の対応が、column 名だけで分かる。
silver の key (`_id`) と gold の surrogate key (`_key`) で suffix を分けるのは、hash で作った key と source の key を取り違えないためである。

### 日付と日時の column

- 日付は `<出来事>_date` とする (`transaction_date`、`snapshot_date`)。
- 日時は `<出来事>_at` とする (`created_at`)。型は `TIMESTAMPTZ` で、時点を表す値だけに使う ([data-modeling.md](data-modeling.md))。
- timezone のない時刻 (floating の予定など) は `<出来事>_local_datetime` とする (`due_local_datetime`)。型は `TIMESTAMP` である。
- 月は `<出来事>_month` とし、値はその月の 1 日の date にする (`transaction_month`、`snapshot_month`)。
- silver 以降では、`date` のように予約語だけの名前を column 名にしない。bronze の `date` は silver で上の名前に変える。

予約語だけの名前は quote が要る場面があり、join した結果でもぶつかるためである。
`_at` と `_local_datetime` を分けるのは、時点を表さない時刻を、時点として比べたり変換したりしないためである。
月を文字列 (`2026-01`) ではなく date で持つのは、日付の column と比べたり、並べ替えたり、`date_trunc` の結果と join したりするときに、型の変換が要らないためである。

### 真偽値の column

真偽値の column は、`is_`、`has_`、`can_`、`should_` のいずれかで始める (`is_transfer`、`has_memo`、`can_withdraw`、`should_notify`)。
prefix は、column 名を「〜か」と問う形で読んだときに自然なものを選ぶ。

prefix を付けるのは、`transfer` のような名詞だけの名前では、真偽値か、振替の相手などの値かが名前から分からないためである。

### 集計の column

集計した値の column は、集計の種類を prefix で示す。

| prefix | 集計 | 続ける名前 | 例 |
|---|---|---|---|
| `num_` | 件数 | 数えるものの複数形 | `num_transactions`、`num_clicks` |
| `sum_` | 合計 | 集計する元の column 名 | `sum_amount_jpy` |
| `avg_` | 平均 | 集計する元の column 名 | `avg_score`、`avg_duration_sec` |
| `min_` | 最小 | 集計する元の column 名 | `min_amount_jpy` |
| `max_` | 最大 | 集計する元の column 名 | `max_amount_jpy` |

元の column 名に単位の suffix があれば、集計した column 名にも残す (`sum_amount_jpy`)。
件数は数なので、単位の suffix を付けない。

prefix で示すのは、同じ元の column から複数の集計を作ったときに、名前がぶつからず、どの集計かが名前だけで分かるようにするためである。
`num_`、`sum_`、`avg_`、`min_`、`max_` は略語だが、集計の prefix としては広く使われているので許す。

元データの列がすでに集計した値であっても、bronze ではこの規則に合わせて名前を変えない (MoneyForward の資産推移の `total_yen`)。

### 単位を持つ column

量を表す column は、末尾に単位を付ける。

| 量 | suffix | 例 |
|---|---|---|
| 金額 | ISO 4217 の通貨の code の小文字 | `amount_jpy`、`amount_usd` |
| 時間 | `_ms`、`_sec`、`_min`、`_hour`、`_day` | `duration_sec`、`latency_ms` |
| 距離 | `_m`、`_km` | `distance_m`、`distance_km` |

単位は上の表の略した表記で書く。
略さずに書くと、`_milliseconds` のように column 名が長くなるためである。
同じ単位に 2 つの表記 (`_sec` と `_seconds`) を混ぜない。
単位を名前に入れるのは、値を足し合わせたり比べたりするときに、単位の違う column を取り違えないためである。

1 つの column に複数の通貨の金額が入るときは、column 名に通貨を付けない。
代わりに、金額の column (`amount`) と通貨の column (`currency_code`) を並べて持つ。
`currency_code` には ISO 4217 の code (`JPY`、`USD`) を入れる。
通貨ごとに column を分ける (`amount_jpy`、`amount_usd`) と、通貨が増えるたびに column と model の変更が要るためである。

通貨の suffix を ISO 4217 の code にするのは、`_dollars` のような通貨の名前では、米ドルか豪ドルかなどが名前から分からないためである。
`currency_code` の値と同じ体系にそろう利点もある。

金額の符号 (支出を負の数で持つか、正の数で持つか) は、column 名では示さない。
符号が何を意味するかは table が表す entity によって違うので、column の description に書く。

## 未確定のこと

- ここに挙げていない単位 (重さ、割合など) の suffix。
- 集計の prefix と単位の suffix 以外で、略語を使ってよいか。
- 命名の規則を lint などで機械的に確かめるか。dbt project を作るときに決める。
