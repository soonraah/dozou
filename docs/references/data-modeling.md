# データモデリングの方針

| 項目 | 内容 |
|---|---|
| ステータス | 暫定 (戦略テストの期間) |
| 作成日 | 2026-12-04 |
| 最終更新日 | 2026-12-16 |
| 適用範囲 | dozou の DuckLake (`dozou`) に置く、すべての table と dbt の model |
| 関連文書 | [naming.md](naming.md) / [data-pipeline.md](data-pipeline.md) / [03-refinement.md](../strategies/personal-data-platform/03-refinement.md) / [2026-12-02-mf-csv-ingest-design.md](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) |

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
| silver | 1 つの source の entity を、きれいで整合した形にする | dbt | source | `slv_money_forward` |
| gold | 分析と可視化のための dimensional model (dim / fact) を作る | dbt | domain + 共通 | `gld_finance`、`gld_common` |
| platinum | 可視化や分析の用途 1 つに合わせた、denormalize した table を作る | dbt | domain + 共通 | `plt_finance`、`plt_common` |

### schema と table の置き場所

schema は、層と単位 (bronze と silver は source、gold 以降は domain) の組ごとに分ける。
domain をまたぐ gold と platinum の table は、`gld_common` と `plt_common` に置く (日付の dim、複数の domain を組み合わせた wide table など)。
schema、table、column と dbt の model の名前は、[naming.md](naming.md) に従う。

table は `dozou.<schema>.<table>` で参照する (`dozou.slv_money_forward.transactions`)。

silver 以降の table も、bronze と同じ DuckLake (`dozou`) に置く。
すべての層を 1 つの catalog から `ATTACH` 1 回で読め、backup の対象も 1 つで済むためである。
ただし、dbt-duckdb が DuckLake に model を書けるかはまだ確かめていない。
dbt project を作る feature の最初に確かめる。

dbt project は top-level の `transformation/` に置く。
`ingestion/` と同じく、tool の名前ではなく役割で名付ける。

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

silver は、source ごとに entity をきれいで整合した形にする層である。
schema は bronze と同じく source ごとに分け、MoneyForward の table は `slv_money_forward` に置く。
1 つの silver の model は 1 つの source だけを読む。

silver を source で分けるのは、bronze から silver への変換 (列名の変更、型、意味の解釈に要る列) が source ごとの整形だからである。
同じ entity を表す複数の source の統合は、silver ではなく gold で行う。

silver で行うことは次のとおりである。

- bronze の行を、entity の粒度 (1 行が何を表すか) をそろえて並べる。粒度は原則として source の粒度に近いままにし、集計しない。
- 意味の解釈に要る列を足す。例えば、資産推移の行が月末かどうかを示す列を足す。
- dlt の管理列 (`_dlt_load_id`、`_dlt_id`) と出所の列 (`_source_file_name`) は silver に持ち込まない。行の出所を追うときは bronze を見る。

silver では、分析の目的に合わせて行を捨てない。
振替を除く、月末の行に絞るといった処理は、何を数えたいかによって変わるので、gold の fact で行う。
silver では、それらの判断に要る列 (`is_transfer`、`is_calculation_target`、月末かどうか) を残す。
[mf-csv-ingest の spec](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) ではこれらを「silver で行う」と書いたが、この文書で gold に移す。

## gold

gold は、分析と可視化のための dimensional model を置く層である。
Kimball 型の dim と fact を、domain ごとの schema (`gld_finance`) に作る。
日付のように domain をまたぐ dim は `gld_common` に置き、各 domain の fact から共有する。
同じ entity を表す source が複数あるときは、dim と fact がそれぞれの `slv_<source>` を読み、union や名寄せをして共通の列名と型にそろえる。

dim と fact を silver ではなく gold に置くのは、次の 2 つの理由による。

- silver の責務 (entity を整合させる) と、分析の形を決める責務を、別の層に分けるためである。1 つの層に両方を載せると、分析の都合で silver の粒度が変わり、他の gold の model に波及しうる。
- silver は source ごとに分けたので、source をまたぐ統合と、domain をまたぐ dim の置き場が silver にはない。

### gold の dim と fact

dim と fact の table 名は [naming.md](naming.md) に従う (`dim_<entity>`、`fct_<業務の出来事>`)。
fact の粒度 (1 行が何を表すか) は、model の description に書く。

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

platinum の table 名は [naming.md](naming.md) に従う。
table の用途 (どの可視化や分析のためか) と粒度は、model の description に書く。

## 時刻と日付

silver 以降では、すべての source と domain の table で、時刻の型を次のようにそろえる。

- 時点を表す値は `TIMESTAMPTZ` で持つ。
- 集計に使う出来事には、日本時間の日付の column を silver で足す (`occurred_at` に対する `occurred_date`)。gold 以降はこれを使い、時刻から日付を作り直さない。
- 時刻を日付にするときは、必ず `AT TIME ZONE 'Asia/Tokyo'` を明示する。dbt では macro `tokyo_date` を使う。
- 時点を表さない値は `TIMESTAMPTZ` にしない。日付だけの値は `DATE`、timezone のない時刻 (floating の予定など) は `TIMESTAMP` にする。

`TIMESTAMPTZ` は時点だけを持ち、日付への変換は session の `TimeZone` に従う。
silver は view なので、`CAST(occurred_at AS DATE)` と書くと、読む側の session によって日付が変わる。
dbt の session を固定しても、DuckDB UI などから読む結果は守れない。

dbt の session の `TimeZone` は、`transformation/profiles.yml` で `UTC` に固定する。
`Asia/Tokyo` の Mac では、timezone を書き忘れた変換も test に通ってしまうためである。

column の名前は [naming.md](naming.md) に従う。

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

gold の dim の surrogate key は、entity の key の hash にする。
source が 1 つの entity では、silver の key (`<entity>_id`) を hash の入力にする。
複数の source を gold で統合する entity では、gold で統合した key を入力にする。source ごとの key が同じ値になりうるときは、source の名前も入力に含める。
SCD type 2 のように 1 つの key に複数の版があるときは、有効開始日も hash の入力に含める。
fact は、dim と同じ入力と式で hash を計算して dim を参照する。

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

## YAML に載せる column

dbt の YAML (source と model) には、source の table と model のすべての column を、`data_type` と一緒に載せる。
YAML は、人と agent が読む data の辞書であり、data test を足すときの土台にもなるためである。

- silver、gold、platinum の model は、model と column の両方に description を書く。
- bronze (source) は、source と table に description を書く。column の description は任意とする。bronze の column は元データの列をそのまま写したもので、意味は silver の description に書くためである。
- column と `data_type` は手で書かず、dbt-osmosis で model から写す。手順と check は README.md の「YAML」の節にある。
- 複数の文の description は `>` で折り返さず、1 行に書く。`>` は改行を半角空白に変えるので、日本語の文の間に空白が入る。dbt-osmosis が長い行を折り返すときは空白の位置で折るので、元の文に戻る。

## description の言語

dbt の YAML に書く `description` は、日本語で書く。
対象は、source と source の table、model、column、unit test の `description` である。
model と unit test の名前、column 名などの識別子は、[naming.md](naming.md) のとおり英語のままにする。

- technical term は英語で書く (view、column、export、unit test など)。
- 文体は常体 (である調) にする。
- column 名や model 名などの識別子は、`` ` `` で囲む (`` `snapshot_date` ``)。

例:

```yaml
- name: is_latest_in_month
  description: >
    同じ暦の月の中で `snapshot_date` が最大の行なら true。過去の月では月末の行になる。
```

日本語にするのは、description を読むのが主に本人であり、日本語の方が速く正確に読めるためである。
technical term を英語にするのは、dbt や DuckDB の docs、column 名と同じ語で書くと、対応が取りやすいためである。

YAML と SQL の comment は、この規則の対象にしない。

## 未確定のこと

- domain の分け方の一覧。今は `finance` (MoneyForward) と `productivity` (Todoist) を決め、ほかの source は取り込むときに決める。
- 可視化の手段 (仮置きは DuckDB UI)。
