# データモデリングの方針

| 項目 | 内容 |
|---|---|
| ステータス | ドラフト (review 中) |
| 作成日 | 2026-12-04 |
| 適用範囲 | dozou の DuckLake (`dozou`) に置く、すべての table と dbt の model |
| 関連文書 | [03-refinement.md](../strategies/personal-data-platform/03-refinement.md) / [2026-12-02-mf-csv-ingest-design.md](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) |

## この文書の位置づけ

dozou のデータを、どの層にどんな形で置くかを決める。
dbt で model を書く agent と人間は、この文書に従う。

[03-refinement.md](../strategies/personal-data-platform/03-refinement.md) では、model を「raw + 軽い medallion」と仮置きしている。
この文書は、その仮置きを戦略テストの期間に使える具体的な規則にしたものである。
方針として確定するのは step 4 (方針策定) であり、テストの結果によって変わりうる。

前回の基盤では、Data Vault から medallion への切り替えで開発が止まった。
同じ失敗を避けるため、ここでは最初の可視化に要ることだけを決め、それ以外は「未確定のこと」に残す。
model を作り直した回数は、戦略テストの指標 E として記録する。

## 3 つの層

medallion architecture にもとづき、bronze、silver、gold の 3 層に分ける。
各層の責務は次のとおりである。

| 層 | 責務 | 書き込む tool | 単位 | schema 名の例 |
|---|---|---|---|---|
| bronze | 元データを、意味を変えずに取り込む | dlt | source | `brz_money_forward` |
| silver | 1 つの domain の entity を、きれいで整合した形にする | dbt | domain | `slv_finance` |
| gold | 分析と可視化のための dimensional model (dim / fact) を作る | dbt | domain + 共通 | `gld_finance`、`gld_common` |

### schema の命名

DuckDB の schema 名は `<層の prefix>_<単位>` とし、prefix で層を示す。

- prefix は `brz_` (bronze)、`slv_` (silver)、`gld_` (gold) の 3 つに限る。
- `<単位>` は snake_case で書く。bronze は source の名前 (`money_forward`)、silver と gold は domain の名前 (`finance`) である。
- domain をまたいで共有する gold の table (日付の dim など) は、`gld_common` に置く。

table は `dozou.<schema>.<table>` で参照する (`dozou.slv_finance.money_forward__transactions`)。

dbt は、既定では profile の schema と model の schema を連結した名前 (`main_slv_finance` など) を作る。
上の名前にそろえるため、dbt project では `generate_schema_name` macro を上書きする。

### 層をまたぐ参照

データは bronze → silver → gold の一方向に流れる。

- silver は bronze だけを読む。bronze は dbt の `source()` で参照し、bronze の schema と dbt の `sources:` を 1 対 1 に対応させる。
- gold は silver と gold だけを読む。bronze を直接読まない。
- 可視化と分析の query は gold だけを読む。

層を飛ばした参照を許すと、同じ整形の規則が silver と gold の両方に書かれ、片方だけが直されるおそれがあるためである。

## bronze

bronze は、元データを **意味を変えずに** 取り込んだ層である。
bronze に書き込むのは dlt の pipeline (`ingestion/`) だけで、dbt は bronze に書き込まない。

「意味を変えない」とは、元データの値が表す事実を変えないことを指す。
「元のファイルと 1 byte も違わない」を意味しない。
次の変換は、事実を変えないので bronze で行ってよい。

- 列名を英語の snake_case に対応づける。
- 型を固定する (日付、整数、真偽値)。型に変換できない値があれば、取り込みを失敗させる。
- 空の文字列を NULL にする。
- 出所を示す列を足す (取り込んだ file 名、file 名から分かる対象の月)。

次の処理は事実を選んだり解釈したりするので、bronze では行わず、silver 以降で行う。

- 行を絞る (振替を除く、資産推移の日次の行を月末に絞る)。
- 値を計算し直す、別の値に置き換える (分類の名寄せ、符号の反転)。
- 複数の source を結合する。

bronze の行の集合は、元データの最新の export の写しとは限らない。
何を残し何を消すかは source ごとに ingestion の spec で決める。
MoneyForward では、家計簿の明細は MoneyForward で消えたら bronze からも消し、資産推移の日次の行は MoneyForward で消えても bronze に残している ([mf-csv-ingest の spec](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md))。

## silver

silver は、domain ごとに entity をきれいで整合した形にする層である。
schema は domain ごとに分け、MoneyForward の table は `slv_finance` に置く。

silver で行うことは次のとおりである。

- bronze の行を、entity の粒度 (1 行が何を表すか) をそろえて並べる。粒度は原則として source の粒度に近いままにし、集計しない。
- 意味の解釈に要る列を足す。例えば、資産推移の行が月末かどうかを示す列を足す。
- 同じ domain の複数の source を、共通の列名と型にそろえる。
- dlt の管理列 (`_dlt_load_id`、`_dlt_id`) と出所の列 (`_source_file_name`) は silver に持ち込まない。行の出所を追うときは bronze を見る。

silver では、分析の目的に合わせて行を捨てない。
振替を除く、月末の行に絞るといった処理は、何を数えたいかによって変わるので、gold の fact で行う。
silver では、それらの判断に要る列 (`is_transfer`、`is_calculation_target`、月末かどうか) を残す。
[mf-csv-ingest の spec](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) ではこれらを「silver で行う」と書いたが、この文書で gold に移す。

### silver の model 名

silver の model 名 (DuckDB の table 名) は次のとおりにする。

- 1 つの source から作る model は `<source>__<entity>` とする (`money_forward__transactions`、`money_forward__asset_snapshots`)。
- 複数の source を統合した model は `<entity>` とする。統合は、同じ entity を表す 2 つ目の source を取り込んだときに初めて作る。source が 1 つのうちに統合用の model を先に作ると、まだ見ていない source に合わせた設計を推測で決めることになるためである。

## gold

gold は、分析と可視化のための dimensional model を置く層である。
Kimball 型の dim と fact を、domain ごとの schema (`gld_finance`) に作る。
日付のように domain をまたぐ dim は `gld_common` に置き、各 domain の fact から共有する。

dim と fact を silver ではなく gold に置くのは、次の 2 つの理由による。

- silver の責務 (entity を整合させる) と、分析の形を決める責務を、別の層に分けるためである。1 つの層に両方を載せると、分析の都合で silver の粒度が変わり、他の gold の model に波及しうる。
- silver は domain ごとに分けたので、domain をまたぐ dim の置き場が silver にはない。

### gold の model 名

- dim は `dim_<entity>` とする (`dim_date`、`dim_category`)。
- fact は `fct_<業務の出来事>` とする (`fct_transactions`、`fct_asset_snapshots`)。
- fact の粒度 (1 行が何を表すか) は、model の description に書く。

dim と fact の join を毎回書くのが負担になったら、可視化 1 枚に対応する集計の table を gold に足してよい。
その命名は、最初に必要になったときに決める。

## materialization と test

| 層 | materialization の既定 | 理由 |
|---|---|---|
| silver | view | データが小さく、bronze が変われば常に最新の値が見える |
| gold | table | 可視化から繰り返し読まれる |

データ量や速度に問題が出るまでは、incremental にしない。

test の既定は次のとおりである。

- silver と gold の各 model の primary key に、dbt の `unique` と `not_null` を付ける。
- fact から dim への key には `relationships` を付ける。
- 条件分岐や計算を含む変換 (振替の判定、月末の判定) は、dbt の unit test で確かめる。dbt の test の書き方の rules は、dbt project を作るときに別に決める。`.claude/rules/pytest.md` は dbt の test には適用しない。

## 未確定のこと

- silver と gold を、bronze と同じ DuckLake (`dozou`) に置くか、別の DuckDB file に置くか。dbt-duckdb が DuckLake に model を書けるかは確かめていない。dbt project を作る feature の最初に確かめる。
- dbt project を置く top-level の directory の名前。
- domain の分け方の一覧。今は `finance` (MoneyForward) だけを決め、Todoist などは取り込むときに決める。
- gold の集計の table の命名。
- 可視化の手段 (仮置きは DuckDB UI)。
