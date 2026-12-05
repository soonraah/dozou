# データモデリングの方針

| 項目 | 内容 |
|---|---|
| ステータス | 暫定 (戦略テストの期間) |
| 作成日 | 2026-12-04 |
| 最終更新日 | 2026-12-05 |
| 適用範囲 | dozou の DuckLake (`dozou`) に置く、すべての table と dbt の model |
| 関連文書 | [data-pipeline.md](data-pipeline.md) / [03-refinement.md](../strategies/personal-data-platform/03-refinement.md) / [2026-12-02-mf-csv-ingest-design.md](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) |

## この文書の位置づけ

dozou のデータを、どの層にどんな形で置くかを決める。
dbt で model を書く agent と人間は、この文書に従う。

[03-refinement.md](../strategies/personal-data-platform/03-refinement.md) では、model を「raw + 軽い medallion」と仮置きしている。
この文書は、その仮置きを戦略テストの期間に使える具体的な規則にしたものである。
方針として確定するのは step 4 (方針策定) であり、テストの結果によって変わりうる。

冒頭のステータスは、規則がどこまで固まっているかを示す。
「暫定 (戦略テストの期間)」は、本人が承認したが、テストの結果によって変わりうることを示す。
「確定」は、step 4 で方針として確定したことを示す。
この文書は本人が PR で承認してから `main` に入れるので、承認の有無はステータスに書かない。
規則を変える PR では、merge の前に最終更新日を更新する。

前回の基盤では、Data Vault から medallion への切り替えで開発が止まった。
同じ失敗を避けるため、ここでは最初の可視化に要ることだけを決め、それ以外は「未確定のこと」に残す。
model を作り直した回数は、戦略テストの指標 E として記録する。

## 4 つの層

medallion architecture の bronze、silver、gold の 3 層に、用途別の table を置く platinum を足した 4 層に分ける。
各層の責務は次のとおりである。

| 層 | 責務 | 書き込む tool | 単位 | schema 名の例 |
|---|---|---|---|---|
| bronze | 元データを、意味を変えずに取り込む | dlt | source | `brz_money_forward` |
| silver | 1 つの domain の entity を、きれいで整合した形にする | dbt | domain | `slv_finance` |
| gold | 分析と可視化のための dimensional model (dim / fact) を作る | dbt | domain + 共通 | `gld_finance`、`gld_common` |
| platinum | 可視化や分析の用途 1 つに合わせた、denormalize した table を作る | dbt | domain + 共通 | `plt_finance`、`plt_common` |

### schema の命名

DuckDB の schema 名は `<層の prefix>_<単位>` とし、prefix で層を示す。

- prefix は `brz_` (bronze)、`slv_` (silver)、`gld_` (gold)、`plt_` (platinum) の 4 つに限る。
- `<単位>` は snake_case で書く。bronze は source の名前 (`money_forward`)、silver、gold、platinum は domain の名前 (`finance`) である。
- domain をまたぐ gold と platinum の table は、`gld_common` と `plt_common` に置く (日付の dim、複数の domain を組み合わせた wide table など)。

table は `dozou.<schema>.<table>` で参照する (`dozou.slv_finance.transactions`)。

silver 以降の table も、bronze と同じ DuckLake (`dozou`) に置く。
すべての層を 1 つの catalog から `ATTACH` 1 回で読め、backup の対象も 1 つで済むためである。
ただし、dbt-duckdb が DuckLake に model を書けるかはまだ確かめていない。
dbt project を作る feature の最初に確かめる。

dbt は、既定では profile の schema と model の schema を連結した名前 (`main_slv_finance` など) を作る。
dbt project は top-level の `transformation/` に置く。
`ingestion/` と同じく、tool の名前ではなく役割で名付ける。

上の名前にそろえるため、dbt project では `generate_schema_name` macro を上書きする。

### model 名と table 名

silver、gold、platinum の dbt の model 名は `<domain>__<table 名>` とする (`finance__transactions`、`finance__fct_transactions`)。
DuckDB の table 名は、model 名から先頭の `<domain>__` を落としたものにする (`slv_finance.transactions`、`gld_finance.fct_transactions`)。

model 名に domain を入れるのは、dbt の model 名が project 全体で一意でなければならないためである。
domain が違えば同じ table 名 (`dim_category` など) を使える。
table 名から domain を落とすのは、schema 名にすでに domain が入っており、完全な名前 (`dozou.slv_finance.finance__transactions`) で domain が二重になるためである。

この変換は、dbt project で `generate_alias_name` macro を上書きして行う。
model ごとに `alias` を書く方法は、書き忘れた model だけ名前の規則から外れるので採らない。
そのため、model の file 名と DuckDB の table 名は一致しない。
table から model の file を探すときは、`<domain>__<table 名>.sql` を探す。

### 層をまたぐ参照

データは bronze → silver → gold → platinum の一方向に流れる。

- silver は bronze だけを読む。bronze は dbt の `source()` で参照し、bronze の schema と dbt の `sources:` を 1 対 1 に対応させる。
- gold は silver と gold だけを読む。bronze を直接読まない。
- platinum は gold と platinum だけを読む。silver と bronze を直接読まない。
- 可視化と分析の query は gold か platinum を読む。

層を飛ばした参照を許すと、同じ整形の規則が 2 つの層に書かれ、片方だけが直されるおそれがあるためである。
可視化に gold を直接読むことを許すのは、dim と fact の join 1 つで済む可視化のために、gold の fact を写しただけの platinum の table を作らずに済ませるためである。

## bronze

bronze は、元データを **意味を変えずに** 取り込んだ層である。
bronze に書き込むのは dlt の pipeline (`ingestion/`) だけで、dbt は bronze に書き込まない。

「意味を変えない」とは、元データの値が表す事実を変えないことを指す。
「元のファイルと 1 byte も違わない」を意味しない。
次の変換は、事実を変えないので bronze で行ってよい。

- 列名を英語の snake_case に対応づける。
- 型を固定する (日付、整数、真偽値)。
- 空の文字列を NULL にする。
- 出所を示す列を足す (取り込んだ file 名、file 名から分かる対象の月)。

元データが期待した形でなければ、取り込みを失敗させてよい。
例えば、ヘッダーが期待と違う、型に変換できない値がある、file 名と中身が食い違う、といった場合である。
失敗させるときは run 全体を止め、何も load しない。
期待と違う行だけを捨てて残りを load すると、どの行が捨てられたかが bronze に残らず、事実を選ぶ処理になるためである。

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

silver の table 名は、source ではなく domain の entity の名前 (`<entity>`) にする (`slv_finance.transactions`、`slv_finance.asset_snapshots`)。
model 名は `finance__transactions` のように、前に `<domain>__` を付ける。

source が 1 つのうちは、その source だけから model を作る。
同じ entity を表す 2 つ目の source を取り込んだら、同じ model の中で union や名寄せを足す。
table 名に source を入れると、2 つ目の source を取り込んだときに統合用の model を新しく作り、gold の参照をすべて付け替えることになるためである。
source ごとの前処理を別の model に分けるか (分けるならその名前) は、2 つ目の source を取り込むときに決める。

## gold

gold は、分析と可視化のための dimensional model を置く層である。
Kimball 型の dim と fact を、domain ごとの schema (`gld_finance`) に作る。
日付のように domain をまたぐ dim は `gld_common` に置き、各 domain の fact から共有する。

dim と fact を silver ではなく gold に置くのは、次の 2 つの理由による。

- silver の責務 (entity を整合させる) と、分析の形を決める責務を、別の層に分けるためである。1 つの層に両方を載せると、分析の都合で silver の粒度が変わり、他の gold の model に波及しうる。
- silver は domain ごとに分けたので、domain をまたぐ dim の置き場が silver にはない。

### gold の model 名

- dim の table 名は `dim_<entity>` とする (`gld_finance.dim_category`、`gld_common.dim_date`)。model 名は `finance__dim_category`、`common__dim_date` になる。
- fact の table 名は `fct_<業務の出来事>` とする (`gld_finance.fct_transactions`、`gld_finance.fct_asset_snapshots`)。model 名は `finance__fct_transactions` になる。
- fact の粒度 (1 行が何を表すか) は、model の description に書く。

gold には、dim と fact 以外の table (wide table や集計) を置かない。
それらは platinum に置く。

## platinum

platinum は、可視化や分析の用途 1 つに合わせた table を置く層である。
gold の dim と fact を join して denormalize した wide table や、可視化 1 枚に対応する集計の table を置く。

platinum は medallion architecture の標準の層ではなく、拡張として使われる名前である。
用途 (wide table、集計、ML の feature など) は使う人によって違うので、dozou では上の意味に限る。

gold と platinum を分けるのは、使い回す形と 1 つの用途に合わせた形を別の層に置くためである。
同じ schema に混ぜると、ある用途の都合で dim や fact の形を変えてよいかの判断が、table ごとにあいまいになる。

platinum の table は、dim と fact の join を可視化のたびに書くのが負担になったときに初めて作る。
最初の可視化の程度 (月ごと、分類ごとの支出) なら、gold の join 1 つで済む見込みであり、platinum を先に作り込むと model の設計に時間が流れるためである。

platinum の table 名は、用途を表す snake_case の名詞句にする (`plt_finance.monthly_expenses_by_category`)。
model 名は、ほかの層と同じく `finance__monthly_expenses_by_category` のように `<domain>__` を付ける。
table の用途 (どの可視化や分析のためか) と粒度は、model の description に書く。

## materialization と test

| 層 | materialization の既定 | 理由 |
|---|---|---|
| silver | view | データが小さく、bronze が変われば常に最新の値が見える |
| gold | table | 可視化から繰り返し読まれる |
| platinum | table | 同上 |

データ量や速度に問題が出るまでは、incremental にしない。

## 冪等性のための model の制約

パイプラインは冪等にする ([data-pipeline.md](data-pipeline.md))。
model の側では、次を守る。

- model の出力に、実行のたびに変わる値 (`current_timestamp`、乱数、`_dlt_load_id`) を入れない。
- surrogate key の決め方は、次の「surrogate key」の節に従う。
- incremental にするときは、[data-pipeline.md](data-pipeline.md) の条件を満たす。

## surrogate key

gold の dim の surrogate key は、silver でそろえた domain の key の hash にする。
SCD type 2 のように 1 つの key に複数の版があるときは、有効開始日も hash の入力に含める。
fact は、silver の key から同じ式で hash を計算して dim を参照する。

dimensional modeling では、surrogate key を business key から切り離す利点として、source の key が採番し直されたり再利用されたりしても fact と dim の対応を保てることが挙げられる。
この利点は、surrogate key が run をまたいで残る場合に得られる。
dozou では gold 以降を毎回作り直すので、fact と dim の対応は run ごとに silver の key で決め直される。
そのため、source の key の変化は、surrogate key の決め方によらず silver で吸収する。

この前提のもとで、次の方法は採らない。

- 作り直すたびに振る連番 (`row_number()` など)。処理の順序で値が変わり、run の前後で比べられない。
- ランダムな UUID。run ごとに値が変わるので、dim を参照する fact を incremental にできず、run の前後を比べるときに business key に戻す手間が要る。hash と比べて、source の key の変化に強くなるわけでもない。

source の key の変化を silver で吸収できないと分かったら、business key と surrogate key の対応表を、作り直さない table として持つことを検討する。
この対応表は入力の履歴で決まるので、作り直せず、backup の対象になる。

test の既定は次のとおりである。

- silver、gold、platinum の各 model の primary key に、dbt の `unique` と `not_null` を付ける。
- fact から dim への key には `relationships` を付ける。
- 条件分岐や計算を含む変換 (振替の判定、月末の判定) は、dbt の unit test で確かめる。dbt の test の書き方の rules は、dbt project を作るときに別に決める。`.claude/rules/pytest.md` は dbt の test には適用しない。

## 未確定のこと

- domain の分け方の一覧。今は `finance` (MoneyForward) だけを決め、Todoist などは取り込むときに決める。
- 可視化の手段 (仮置きは DuckDB UI)。
