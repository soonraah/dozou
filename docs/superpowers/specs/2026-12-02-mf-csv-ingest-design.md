# MoneyForward の CSV を bronze に取り込む設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-02) |
| 作成日 | 2026-12-02 |
| 規模 | 小さな変更 (1 branch) |
| feature | `mf-csv-ingest` |
| 関連文書 | [03-refinement.md](../../strategies/personal-data-platform/03-refinement.md) / [2026-11-27-agent-data-tooling-design.md](2026-11-27-agent-data-tooling-design.md) |

## 目的

personal-data-platform の戦略テストの 1 本目の切り口 (MoneyForward: 月次の手作業 CSV → bronze → 軽い model → 可視化 1 枚) のうち、bronze までを作る。
MoneyForward から download した 2 種類の CSV を、dlt で local の DuckLake に取り込む。

将来は、通常のデータ更新を GitHub (Actions) に一本化したい。
そのため、CSV の読み先は config で S3 に差し替えられる形にしておく。

## 目標と非目標

目標は次のとおりである。

- 家計簿 (収入・支出詳細) と資産推移の CSV を、型と列名を固定した bronze の table に取り込む。
- 同じ file を何度取り込んでも、結果が変わらない。
- MoneyForward 側で消えた明細は、bronze からも消える。
- dbt (次の feature) から bronze を読める見通しを、素の DuckDB で確かめる。

次のものは対象にしない。

- silver 以降の model、可視化。これは別の feature で行う。
- S3 の bucket、IAM、GitHub Actions の workflow。Todoist と共通の基盤として、別の feature で作る。bronze を cloud 側のどこに書くか (S3 の Parquet か、cloud に置いた DuckLake の catalog か) もそこで決める。
- MoneyForward からの CSV の download。本人が手作業で行う。
- DuckLake の backup。

## 入力

対象は次の 2 種類である。いずれも cp932 で、ヘッダー行を持つ。

| 種類 | file 名 | 単位 | 列 | key |
|---|---|---|---|---|
| 家計簿 | `収入・支出詳細_YYYY-MM-DD_YYYY-MM-DD.csv` | 1 file = 1 か月 | `計算対象`, `日付`, `内容`, `金額（円）`, `保有金融機関`, `大項目`, `中項目`, `メモ`, `振替`, `ID` | `ID` |
| 資産推移 | `資産推移月次.csv` | 1 file = 全期間 | `日付`, `合計（円）`, `預金・現金（円）`, `株式(現物)（円）`, `投資信託（円）`, `債券（円）`, `暗号資産（円）`, `年金（円）`, `ポイント（円）` | `日付` |

本人が置いたサンプル (`tmp/data/sample/money_forward/`、commit しない) を 2026-12-02 に確認した結果は次のとおりである。値は出力せず、形式と集計だけを見た。

- どちらも cp932 で読め、UTF-8 では読めない。BOM はなく、改行は LF である。
- 家計簿は 263 行で、`ID` は全行で一意かつ空がない。`日付` は `YYYY/MM/DD` で、すべて file 名の期間に収まる。`計算対象` と `振替` は `0` か `1` である。`メモ` は全行が空である。
- 資産推移は 170 行で、`日付` は全行で一意である。月末の行に加えて、直近約 1 か月は日次の行がある。`合計` は内訳の和に一致する。
- 以前の repo (`my-data-platform`) の資産推移は 8 列 (`預金・現金・暗号資産` が 1 列) だったが、今は 9 列である。MoneyForward は列を予告なく変えうる。

## 設計

### 構成

| 要素 | 値 |
|---|---|
| destination | dlt の `ducklake` |
| DuckLake の名前 (`ducklake_name`、DuckDB で `ATTACH` するときの database 名) | `dozou` |
| catalog | sqlite。`~/.local/share/dozou/dozou.sqlite` |
| data | `~/.local/share/dozou/dozou.files/` |
| pipeline 名 | `dozou_money_forward` |
| dataset (DuckDB の schema) | `brz_money_forward` |
| table | `transactions` (家計簿)、`asset_snapshots` (資産推移) |
| CSV の読み先 | config の `bucket_url` で指定する。今回は local の directory (`file://`)。将来は `s3://` に差し替える |

- table は `dozou.brz_money_forward.transactions` のように参照する。
- catalog と data を repo の外に置くのは、worktree ごとに別の DuckLake ができるのを防ぎ、実データを誤って commit しないためである。
- repo には home directory の絶対 path を書かない。既定の path は code の中で home から組み立てるか、環境変数で渡す。
- dataset は source ごとに分ける。table 名に source の prefix が要らず、dlt の管理 table (`_dlt_loads` など) も source ごとに分かれ、dbt の `sources:` と 1 対 1 に対応するためである。

### 読み込み

- dlt の `filesystem` source で file を列挙し、標準の `csv` module で読む小さな transformer を書く。`read_csv()` は pandas が要り、pandas は依存に入っていないため使わない。
- 毎回、読み先にある全 file を読む。file は月に 1 つずつ増えるだけで小さく、取り込みは冪等なので、`modification_date` による incremental の状態は持たない。
- 列は位置ではなくヘッダー名で対応づける。ヘッダーが期待と完全に一致しない file (列の過不足、名前の違い) は、その run 全体を失敗させ、何も load しない。
- 型の変換に失敗した値 (日付として読めない、整数でない、`計算対象` や `振替` が `0` と `1` 以外) も、run 全体を失敗させる。
- 家計簿の行の `日付` が、file 名の期間に収まらない場合も失敗させる。
- 読み先に CSV が 1 つもない場合も失敗させる。dlt の `filesystem` source は存在しない directory を空として扱うので、path を打ち間違えても何も load せずに成功してしまうためである (実データでの実行で判明した)。
- 家計簿の file 名の期間が暦の 1 か月ちょうどでない場合と、同じ月の file が 2 つある場合も失敗させる。同じ月の古い file が残っていると、新しい file で消えた明細が古い file から戻ってしまうためである。

### bronze の table

列名は英語の snake_case に明示的に対応づけ、型を固定する。
推論に任せると、全行が空の `メモ` などの列が作られないおそれがあるためである。

`transactions`:

| 元の列 | 列名 | 型 |
|---|---|---|
| `計算対象` | `is_calculation_target` | bool |
| `日付` | `date` | date |
| `内容` | `description` | text |
| `金額（円）` | `amount_yen` | bigint |
| `保有金融機関` | `financial_institution` | text |
| `大項目` | `major_category` | text |
| `中項目` | `minor_category` | text |
| `メモ` | `memo` | text |
| `振替` | `is_transfer` | bool |
| `ID` | `id` | text (primary key) |
| (file 名から) | `source_month` | date。file 名の期間の開始日 (merge key) |
| (追加) | `_source_file_name` | text |

`asset_snapshots`:

| 元の列 | 列名 | 型 |
|---|---|---|
| `日付` | `date` | date (primary key) |
| `合計（円）` | `total_yen` | bigint |
| `預金・現金（円）` | `cash_and_deposits_yen` | bigint |
| `株式(現物)（円）` | `stocks_yen` | bigint |
| `投資信託（円）` | `investment_trusts_yen` | bigint |
| `債券（円）` | `bonds_yen` | bigint |
| `暗号資産（円）` | `crypto_yen` | bigint |
| `年金（円）` | `pension_yen` | bigint |
| `ポイント（円）` | `points_yen` | bigint |
| (追加) | `_source_file_name` | text |

取り込み日時は列として足さない。
dlt が各行に付ける `_dlt_load_id` と、`_dlt_loads` table の `inserted_at` で分かるためである。
列として足すと run ごとに値が変わり、冪等性の test (完了基準 2.2) で比べにくくなる。

空の文字列は NULL にする。
bronze では値の意味を変えない。資産推移の日次の行を月末に絞る、振替を除く、といった処理は silver で行う。

### 書き込みと削除の伝播

どちらも `write_disposition` は `merge`、strategy は `delete-insert` とする。

- `transactions` は、`primary_key` を `id`、`merge_key` を `source_month` にする。ある月の file を取り込むと、bronze にあるその月の行をすべて消してから、file の行を入れる。これで MoneyForward 側で消えた明細が bronze からも消え、他の月の行は残る。
- `asset_snapshots` は、`primary_key` を `date` にする。過去の日付の値が変わった場合は、新しい値で上書きする。

資産推移は、MoneyForward の側で行が消える。
サンプルでは、直近約 1 か月は日次の行があり、それより前は月末の行だけになっている。
つまり、来月の export では今月の日次の行の大半が消える。

この行は bronze に残す (本人が選択、2026-12-02)。
家計簿の明細は本人が訂正して消すものだが、資産推移の日次の行は MoneyForward の保存期間の都合で消えるだけで、値は正しい。
捨てると取り戻せないため、export を重ねて日次の推移を自前で残す。
export が 1 か月以上空くと日次の行に穴が開くこと、bronze が最新の export の写しではなくなることは受け入れる。
月末の行に絞る処理は silver で行う。
`replace` で export と完全に一致させる案は採らなかった。

`delete-insert` で `primary_key` と `merge_key` を併用したときの削除の条件と、dlt の `ducklake` destination が `delete-insert` に対応しているかは、docs (dlt 1.18.1 の index) では確かめきれていない。
実装の最初に、dlt 1.32.0 で小さな spike を行って確かめる。
対応していない場合は、本人に相談したうえで、戦略の逃げ道どおり destination を普通の DuckDB (`dozou.duckdb`) に替える。

### 依存関係

`pyproject.toml` の `dlt[duckdb]` を `dlt[ducklake]` に変え、`uv.lock` を更新する。
pandas は入れない。

### code と test の置き場所

- pipeline の code は `ingestion/money_forward.py` に置く。
  - directory は tool 名ではなく役割で名付ける。後から追加する dbt project も data pipeline なので、`pipelines/` では区別がつかない。また、`dlt/` は pytest の `pythonpath = ["."]` の下で、install した `dlt` package を隠してしまう。
- test は `tests/` に置く。fixture の CSV は `tests/fixtures/money_forward/` に置き、cp932 で書く。値はすべて架空とし、サンプルや実データから写さない。
- test は pytest の `tmp_path` に DuckLake を作る。`~/.local/share/dozou/` には触れない。
- top-level に `ingestion/` と `tests/` が増えるので、AGENTS.md のプロジェクト構成の表を更新する。

### 実行方法

本人が次の command で実行する。

```bash
uv run python ingestion/money_forward.py
```

CSV の読み先は `.dlt/config.toml` (または環境変数) で指定する。
agent は実データの CSV と `~/.local/share/dozou/` を読まない。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる (pytest を含む)。
2. pytest で、fixture に対して次を確かめる。
   1. 2 種類の CSV を取り込むと、table の行数が fixture の行数に一致し、列名と型が上の表のとおりになる。全行が空の列 (`memo`) も作られる。
   2. 同じ file を 2 回取り込んでも、行数と値が変わらない。
   3. ある月の file から 1 行を消し、別の 1 行の金額を変えて取り込み直すと、消した行は bronze から消え、変えた行は新しい値になり、他の月の行は変わらない。
   4. 資産推移の file で過去の日付の値を変えて取り込み直すと、その行が新しい値になる。日次の行を消した file を取り込み直しても、消した日付の行は bronze に残り、行数は変わらない。
   5. ヘッダーが期待と違う file (列が 1 つ多い、列名が違う) を置くと、run が失敗し、table の行数が変わらない。
   6. 家計簿の file に、file 名の期間の外の日付の行があると、run が失敗する。
   7. 家計簿の file 名の期間が 1 か月ちょうどでない場合と、同じ月の file が 2 つある場合に、run が失敗する。
3. pytest で作った DuckLake を、dlt を使わずに素の DuckDB から `ATTACH 'ducklake:sqlite:<catalog>' AS dozou` で開き、`SELECT count(*) FROM dozou.brz_money_forward.transactions` が成功する。dbt-duckdb も同じ `ATTACH` で読むので、次の feature の見通しを確かめる意味がある。
4. 本人が実データで 1 回実行し、`brz_money_forward` の 2 つの table の行数が、元の CSV のデータ行数と一致することを確かめる (人間が確認)。`transactions` は全 file の行数の合計、`asset_snapshots` は `資産推移月次.csv` の行数と比べる。初回の実行なので、日次の行は溜まっておらず一致する。
5. `uv tree --frozen` に `pandas` が含まれない。

## 未確定のこと

- `delete-insert` で `primary_key` と `merge_key` を併用したときの挙動と、`ducklake` destination での対応 (上記の spike で確かめる)。
- sqlite の catalog を、dlt の書き込み中に DuckDB UI から開けるか。今回は確かめず、次の feature で可視化するときに確かめる。
- `~/.local/share/dozou/` を Claude Code の sandbox の `denyRead` に入れるか。今回は agent が触らない運用で済ませ、設定は変えない。
- MoneyForward の support page (download の単位や plan の制限) は 403 で読めなかった。

## builder に任せること

- transformer と config の細部 (環境変数の名前、file の glob、error message の文面)。
- fixture の CSV の中身。
- spike の書き方。spike の code は commit しない。
