# MoneyForward の gold の model の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-08) |
| 作成日 | 2026-12-07 |
| 規模 | project (1 branch) |
| feature | `finance-gold` |
| Issue | [soonraah/dozou#19](https://github.com/soonraah/dozou/issues/19) |
| 関連文書 | [data-modeling.md](../../references/data-modeling.md) / [data-pipeline.md](../../references/data-pipeline.md) / [naming.md](../../references/naming.md) / [2026-12-06-silver-by-source-design.md](2026-12-06-silver-by-source-design.md) / [2026-12-05-mf-silver-design.md](2026-12-05-mf-silver-design.md) |

## 目的

personal-data-platform の戦略テストの 1 本目 (MoneyForward → bronze → 軽い model → 可視化 1 枚) のうち、silver の次の gold を作る。
本人が最初に見たいものは、**月ごと・分類ごとの支出** と **資産の推移** である (本人、2026-12-07)。
この 2 つを、`gld_finance` の dim と fact の join 1 つで描けるようにする。

gold は冪等であり、過去の月の修正も再実行で反映できる状態にする (本人、2026-12-07)。
gold の model はすべて table にし、毎回 silver から作り直してこれを満たす。
incremental の model は、データ量が小さい間は作らない (本人、2026-12-08)。経緯は Approaches に書く。

## 目標、非目標、反目標

目標は次のとおりである。

- `gld_finance` に `dim_category`、`fct_transactions`、`fct_asset_snapshots` を作る。
- sample の model (`slv_sample`、`gld_sample`) と、その unit test を消す (naming.md の「最初の本番の gold の model を作る feature で消す」)。
- naming.md と README.md を、この feature の決定に合わせて直す。
- 本人が実データの lake で gold を build できるようにする。

次のものは対象にしない。

- 可視化そのもの (DuckDB UI で query を書くこと)。gold が join 1 つで描ける形であることまでを確かめる。
- `gld_common.dim_date`、`dim_financial_institution`、`dim_asset_type`。2 つの可視化に要らないためである (Approaches の B)。
- platinum の table。
- incremental の model。API で取り込む source の feature か、パイプラインを GitHub Actions で実行する feature で扱う。
- 分類の名寄せや、分類の master の seed (前の基盤の `money_forward__main_group.csv` など)。

反目標は次のとおりである。

- bronze の過去の月の修正や削除が、gold に反映されないまま残る。
- test や `init.sh` が実データの lake (`~/.local/share/dozou/`) を開く。
- 可視化の都合で silver の粒度や規則を変える。

## Approaches

### model の形

- **A. 最小の star schema (採用)**: `dim_category` と、明細と資産の 2 つの fact だけを作る。月ごとの集計は `date_trunc` で足りるので、日付の dim は作らない。
- B. Kimball に忠実な形: A に `gld_common.dim_date`、`dim_financial_institution`、`dim_asset_type` を足す。後から切り口を増やしやすいが、2 つの可視化に使わない model と test が増え、指標 E (model 設計で止まる) の失敗に近づく。
- C. 可視化に合わせた fact: 支出だけの `fct_expenses` と、資産の横持ちの月次の fact を作る。可視化の SQL は短いが、収支を見たくなると作り直しになる。用途に合わせた形は platinum の役割である。

本人が A を選んだ (2026-12-07)。
前の基盤の分類の seed は使わない。収入か支出かは金額の符号で分かり、seed は MoneyForward が分類を足すたびに手で直す必要があるためである。

### incremental にするか

本人は当初、fact を incremental の model にすることを望んだ (2026-12-07)。
API で取り込む source では incremental な運用になる見込みが高く、その型を先に作っておきたいためである。
検討した形は、実行する人が var `months` で更新する月を渡し、2 つの fact をその月だけ `delete+insert` (`unique_key` は月の column) で入れ替えるものだった。
どの月が変わったかは取り込みを実行する人 (将来は GitHub Actions) が知っており、すべての fact を同じ月の指定で実行でき、過去の月も指定して再実行できる。

その後、本人が table にすることを選んだ (2026-12-08)。理由は次のとおりである。

- 冪等で過去の月を再実行できるという目的は、毎回作り直す table でも満たせる。incremental で増えるのは「指定した月だけを書き換える」ことだけで、今のデータ量では利点がない。
- `months` を渡す側 (GitHub Actions) がまだなく、API の source では範囲の決め方 (cursor、日付の範囲) が違う形になりうる。使う場面と一緒に作る方がよい型になる。
- dbt-duckdb の `delete+insert` が DuckLake で動くかは未確認で、指標 E (model 設計に時間が流れる) の失敗に近づく。
- 月の column (`transaction_month`、`snapshot_month`) を今のうちに持てば、後で incremental にしても table の形と可視化の query は変わらない。

incremental の範囲の決め方として、ほかに次を検討して退けた。後の feature の参考に残す。

- 直近の N か月を毎回流し直す: N か月より前の修正が反映されず、full-refresh の結果と一致する保証がない。
- 月ごとの指紋 (件数と行の hash の和) を silver と gold で比べ、違う月を流し直す: 正しいが、毎回 silver を全部読むので、作り直しと実質の差がない。
- `merge` の `when not matched by source then delete` で削除を反映する: dbt-duckdb の docs に記載がなく、DuckLake の MERGE には `when_matched` の action が 1 つまでという制約がある。

## 設計

### file の置き場所

```text
transformation/
  models/gold/finance/
    finance__dim_category.sql            # 追加
    finance__fct_transactions.sql        # 追加
    finance__fct_asset_snapshots.sql     # 追加
    _finance__models.yml                 # 説明と data test (追加)
    _finance__unit_tests.yml             # unit test (追加)
  models/silver/sample/                  # 削除
  models/gold/sample/                    # 削除
```

3 つの model は、gold の既定の materialization (今の `dbt_project.yml` のとおり table) のままにする。

### `gld_finance.dim_category`

1 行 = MoneyForward の分類 (大項目と中項目の組) 1 つ。

| column | 型 | 内容 |
|---|---|---|
| `category_key` | text (primary key) | `major_category` と `minor_category` の組の hash |
| `major_category` | text | 大項目 |
| `minor_category` | text | 中項目 |

- silver の明細 (`slv_money_forward.transactions`) のすべての行から、組を distinct で取る。振替や計算対象外の行の分類も含める (私の判断)。fact で除いた行の分類が dim にあっても害はなく、行を選ぶ判断を dim に持ち込まないためである。
- 分類には silver の key がないので、hash の入力は 2 つの列の組にする (data-modeling.md の「entity の key の hash」)。区切りを挟み、`("a", "bc")` と `("ab", "c")` が同じ hash にならないようにする。bronze では空の分類が NULL になりうるので、NULL と空の文字列や他の値を区別でき、NULL を含む組でも hash が NULL にならない式にする。式は builder に任せる。

### `gld_finance.fct_transactions`

1 行 = 収支の計算に含める家計簿の明細 1 件。

| column | 型 | 内容 |
|---|---|---|
| `transaction_id` | text (primary key) | silver の `transaction_id` |
| `transaction_date` | date | 明細の日付 |
| `transaction_month` | date | `transaction_date` の月の 1 日 |
| `category_key` | text | `dim_category` への key |
| `description` | text | 明細の内容 |
| `amount_jpy` | bigint | 金額。支出は負、収入は正 (silver のまま) |
| `financial_institution` | text | 明細が属する金融機関や口座 |
| `memo` | text | メモ |

- `is_transfer` が true の行と、`is_calculation_target` が false の行を除く (data-modeling.md の「振替を除く処理は gold の fact で行う」)。2 つの列は fact に持ち込まない。
- 収入と支出の両方を残す。支出の可視化では `amount_jpy < 0` で絞る。
- `financial_institution` と `memo` は、dim を作らずに fact の属性として持つ (私の判断)。dim を作らないこと (Approaches の B) を決めたので、明細を見るときに silver に戻らずに済むようにする。

可視化の例 (月ごと・分類ごとの支出):

```sql
select f.transaction_month, c.major_category, -sum(f.amount_jpy) as sum_expense_jpy
from dozou.gld_finance.fct_transactions as f
inner join dozou.gld_finance.dim_category as c using (category_key)
where f.amount_jpy < 0
group by all
order by all
```

### `gld_finance.fct_asset_snapshots`

1 行 = ある月の、ある資産の種類の残高。silver の wide の形を、資産の種類ごとの縦持ちにする。

| column | 型 | 内容 |
|---|---|---|
| `snapshot_month` | date | 月の 1 日 |
| `asset_type` | text | 資産の種類 |
| `snapshot_date` | date | 値を取った日 (その月の `is_latest_in_month` の行の `snapshot_date`) |
| `amount_jpy` | bigint | 残高 (円) |

- primary key は (`snapshot_month`, `asset_type`) である。
- silver の `is_latest_in_month` が true の行だけを使う。過去の月は月末の行、当月はそれまでに取り込んだ最新の行になる。
- `asset_type` は 7 種類で、silver の column 名から `_jpy` を落とした値にする (`cash_and_deposits`、`stocks`、`investment_trusts`、`bonds`、`crypto`、`pension`、`points`) (私の判断)。`total_jpy` は持ち込まない。種類ごとの値の和で得られ、和を取ると二重に数えるためである。
- `snapshot_date` を残すのは、当月の値が何日時点かを可視化で示せるようにするためである。

可視化の例 (資産の推移): `select snapshot_month, asset_type, amount_jpy from dozou.gld_finance.fct_asset_snapshots order by all` を積み上げ面グラフにする。

### test

#### dbt の data test

- 3 つの model の primary key に `unique` と `not_null` を付ける。`fct_asset_snapshots` の key は 2 列の組なので、組の一意性を確かめる書き方は builder に任せる (package を足さずに書ける形にする)。
- `fct_transactions.category_key` に、`dim_category.category_key` への `relationships` を付ける。

#### dbt の unit test

`_finance__unit_tests.yml` に置き、名前と書き方は既存の型 (`<model>__<振る舞い>`、inline の dict、要る列だけ) に従う。
少なくとも次を確かめる。

- `fct_transactions`: 振替の行と計算対象外の行を除き、収入と支出の行を残す。`transaction_month` が月の 1 日になる。
- `fct_asset_snapshots`: `is_latest_in_month` の行だけを使い、7 種類の縦持ちにする。`total_jpy` を持ち込まない。
- `dim_category`: 同じ組が複数の明細にあっても 1 行になる。

#### pytest

`tests/transformation/` に、fixture の bronze を取り込んだ lake で `dbt build` を実行し、`gld_finance` を素の DuckDB で確かめる test を足す。
bronze の修正の反映を確かめる test では、fixture から helper で変形した CSV を取り込み直して bronze を変え (`.claude/rules/pytest.md` の「fixture の入力」)、もう一度 build する。

### 既存の test と script の変更 (本人の承認が要る)

sample の model を消すので、次を変える。
確かめていることは変えず、対象の model と期待値だけを変える。
この変更は、この spec の承認で本人の承認とする。

- `tests/transformation/test_dbt_project_build.py`
  - 2.2 (`test_writes_the_sample_models_with_the_naming_rules`): schema の期待値を `[gld_finance, main, slv_money_forward]` に、table の期待値を `gld_finance` の 3 つの BASE TABLE と `slv_money_forward` の 2 つの VIEW にする。sample の行の比較は、`gld_finance` の table の行数が 0 でないことに置き換える。関数名は sample を含まない名前に変える。
  - 2.3 (`test_writes_the_gold_table_as_parquet_files`): 対象を `gld_finance.fct_transactions` にする。
  - 2.4、2.5 と marker のない build の test: `sample_rows` を `gld_finance` の 3 つの table の行に置き換える。
  - 2.6 (名前の規則の違反): 違反する model を置く directory (`models/silver/sample/` など) は、test の中で作る使い捨ての project の中なので、そのままでよい。sample の model がなくなっても成り立つかを builder が確かめる。
- `transformation/scripts/` と `init.sh` で sample の model を名指ししている箇所があれば、`gld_finance` の model に置き換える。

### docs の変更

- data-modeling.md と data-pipeline.md は変えない。「データ量や速度に問題が出るまでは、incremental にしない」の規則のとおりにするためである。
- naming.md: 月を表す column の名前 `<出来事>_month` (値は月の 1 日の date) を、日付と日時の column の節に足す。sample の model の例外の記述を消す。最終更新日を直す。
- README.md の dbt の節: 実データの lake で gold を build する command を書く。sample の model に触れた記述を消す。
- AGENTS.md: top-level の directory は変わらないので、表は変えない。

### 実データの lake での実行

本人が、取り込みの後に次のような command で silver と gold を build する。

```bash
uv run dbt build --select silver.money_forward gold.finance --project-dir transformation --profiles-dir transformation
```

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる。step 6 で、`gld_finance` の model の unit test が PASS する。成功した後に、`tmp/` に使い捨ての lake が残らない。
2. pytest で、fixture の bronze を取り込んだ lake に `dbt build` を実行し、次を確かめる。
   1. build が成功し、`gld_finance` に `dim_category`、`fct_transactions`、`fct_asset_snapshots` が BASE TABLE として作られる。column 名と型が上の表のとおりである。`slv_sample` と `gld_sample` の schema がない。
   2. `fct_transactions` の行が、silver の明細のうち `is_transfer` が false かつ `is_calculation_target` が true の行と、key と値で一致する。`dim_category` と join すると、すべての行に分類が付く。
   3. `fct_asset_snapshots` の行が、silver の `is_latest_in_month` の行の 7 種類の値と一致する (fixture の月ごとに 7 行)。
   4. 一度 build した後に、bronze の過去の月の明細を変え (1 行を消し、1 行の金額を変える)、資産推移の過去の月の値を変えてから、もう一度 build すると、`fct_transactions` と `fct_asset_snapshots` が新しい bronze から 1 回で build した結果と一致する。
   5. 2 回 build しても、gold の行と値が変わらない。
   6. primary key の `unique` と `not_null`、`relationships` の data test が実行され、pass する。
3. unit test の期待値を 1 か所壊すと、step 6 が exit 1 で失敗する (確かめた後に戻す)。失敗した後も、`tmp/` に使い捨ての lake が残らない。
4. 既存の `tests/transformation/test_dbt_project_build.py` の test が、上の「既存の test と script の変更」の範囲の変更だけで pass する。`grep -rn "sample__examples\|sample__fct_examples\|slv_sample\|gld_sample" transformation tests init.sh README.md --exclude-dir=target --exclude-dir=logs` が何も出力しない (2.6 の入力の `models/silver/sample/sample__stray.sql` などは、test が使い捨ての project に置く path で、sample の model ではないので対象にしない)。
5. naming.md と README.md が、上の「docs の変更」のとおりに直っている。pymarkdown が pass する。
6. 本人が実データの lake で上の command を実行し、成功する。次を人間が確かめる。
   1. `fct_transactions` の行数が、silver の明細のうち振替でなく計算対象の行数と一致する。
   2. `fct_asset_snapshots` の行数が、silver の `is_latest_in_month` の行数の 7 倍と一致する。
   3. DuckDB UI で、上の「可視化の例」の 2 つの query が結果を返す。

## 未確定のこと

- incremental の model をいつ、どの source で作るか (非目標を参照)。

## builder に任せること

- model の SQL の書き方 (CTE の分け方、column の並び、縦持ちにする書き方)。
- `category_key` の hash の式。
- `fct_asset_snapshots` の組の一意性の test の書き方。
- unit test の具体的な行と名前。
- pytest の test の名前、file の分け方、helper。
