# silver の schema を source で分ける設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-06) |
| 作成日 | 2026-12-06 |
| 規模 | 小さな変更 (1 branch) |
| feature | `silver-by-source` |
| 関連文書 | [Issue #17](https://github.com/soonraah/dozou/issues/17) / [data-modeling.md](../../references/data-modeling.md) / [naming.md](../../references/naming.md) / [2026-12-05-mf-silver-design.md](2026-12-05-mf-silver-design.md) |

## 目的

silver の schema の単位を、domain から source に変える (Issue #17)。
bronze から silver への変換 (列名の変更、型、意味の解釈に要る列) は source ごとの整形なので、bronze と同じく source で分けた方が、層の責務と置き場所が一致する。
MoneyForward の silver は `slv_finance` から `slv_money_forward` に移る。

## 目標と非目標

目標は次のとおりである。

- [data-modeling.md](../../references/data-modeling.md) と [naming.md](../../references/naming.md) で、silver の単位を source にし、同じ entity を複数の source から集める統合を gold で行う規則にする。
- MoneyForward の silver の model を `models/silver/money_forward/` に移し、`slv_money_forward.transactions` と `slv_money_forward.asset_snapshots` にする。
- 実データの lake に残る `slv_finance` を消す。手順は 1 回限りなので README には残さず、PR と `claude-progress.md` に記録する (本人の判断、2026-12-06)。

次のものは対象にしない。

- gold と platinum の単位。domain (`gld_finance`、`gld_common`) のままにする。
- model の中身 (SQL の select、column、materialization)。場所と名前だけを変える。
- sample の model (`models/silver/sample/`)。bronze の source を持たないが、最初の本番の gold の feature で消す予定なので、そのままにする。
- 過去の spec と `feature_list.json` の過去の feature の `evidence`。その時点の記録として残す。

反目標は次のとおりである。

- agent が実データの lake の `slv_finance` を消す。消すのは人間である。
- silver の model の出力 (行と column) が変わる。

## Approaches

同じ entity を表す 2 つ目の source を取り込んだとき、統合をどこで行うかで 2 案を比べた。

- **A. gold で統合する (採用)**: silver は source ごとに 1 対 1 で整形し、gold の dim と fact が複数の `slv_<source>` を読んで union や名寄せをする。silver の責務が「1 つの source をきれいにする」に絞られ、Issue の考え方にいちばん合う。gold の model が source の数だけ参照を持つ。
- B. silver の中に domain 単位の中間 model を置く: gold は 1 つの model を読めば済むが、domain での分け方を silver に戻すことになり、Issue の目的と逆行する。

本人が A を選んだ (2026-12-06)。

## 設計

### 文書の規則

- 層の単位: bronze と silver は source、gold と platinum は domain (と `common`)。
- silver の schema、model の directory、dbt の `source()` の名前、bronze の schema の `<単位>` をそろえる (`brz_money_forward` → `source('money_forward', ...)` → `models/silver/money_forward/` → `slv_money_forward`) (私の提案)。
- silver の model 名は `<source>__<table 名>`、table 名は entity の名前 (複数形) のままにする (`money_forward__transactions` → `slv_money_forward.transactions`)。
- naming.md の「silver の table 名に source を入れない」の節は、「silver は source ごとに分け、統合は gold で行う」という内容と理由に置き換える。table 名に source を入れないこと自体は、schema 名に source が入るので変わらない。
- data-modeling.md の silver の節から「同じ domain の複数の source を共通の列名と型にそろえる」を gold の節に移す。gold を置く理由の「silver は domain ごとに分けたので、domain をまたぐ dim の置き場が silver にはない」は、silver が source ごとであることに合わせて書き直す。
- silver の key の column (`<entity>_id`) の説明の「domain の key」は、source の key に合わせて書き直す。
- 両文書の最終更新日を更新する。

どこまで書き直すか (例の差し替え、表現の細部) は builder に任せる。

### dbt project

- `models/silver/finance/` を `models/silver/money_forward/` に移し、file 名、YAML の model 名、unit test の `name` と `model` の `finance__` を `money_forward__` にする。unit test の YAML は `_money_forward__unit_tests.yml` になる。
- macro (`generate_schema_name`、`generate_alias_name`) は `models/<layer>/<単位>/` から名前を作るので、ロジックは変えない。comment と error message の `<domain>` を、silver では source であることが分かる表現にする (私の判断)。error message は `dozou naming rule:` で始まることを保つ (`test_dbt_project_build.py` の 2.6 が確かめている)。

### test

- `tests/transformation/test_finance_silver_build.py` を `test_money_forward_silver_build.py` に、class `TestFinanceSilver` を `TestMoneyForwardSilver` にする (pytest の rules の file 名と class 名に合わせる、私の判断)。
- 期待値の `slv_finance`、`model.dozou.finance__`、data test の名前 (`unique_finance__...` など) を新しい名前にする。
- `test_dbt_project_build.py` の 2.2 の schema の絞り込みと期待値の `slv_finance` を `slv_money_forward` にする。
- 既存の test の変更は、この spec の承認に含める。assert の意味 (何を確かめるか) は変えず、名前だけを変える。
- mf-silver の `criterion` marker は残す (振る舞いは名前以外同じ)。silver の schema が `slv_money_forward` であることを確かめる test に `silver-by-source` の marker を足す。

### README と init.sh

- README の `## dbt` の節の `slv_finance` と `--select silver.finance` を `slv_money_forward` と `--select silver.money_forward` にする。unit test の置き場所の説明の `_<domain>__unit_tests.yml` を、silver では source の名前になることが分かる表現にする。
- 移行の手順 (実データの lake で `slv_money_forward` を build し、行数を bronze と比べ、`slv_finance` の 2 つの view と schema を消す) は README に書かず、PR の本文と `claude-progress.md` に残す。dbt は名前の変わった model の古い view を消さないので、人間が一度だけ実行する。当初は README に書く設計だったが、1 回限りの作業なので本人の判断で外した (2026-12-06)。
- `init.sh` は `silver.finance` を参照していないので変えない (確かめ済み)。

## 完了基準

1. `bash init.sh` が exit 0 で終わり、step 6 で unit test が PASS する。
2. fixture の bronze から build すると、`slv_money_forward` に `transactions` と `asset_snapshots` の view ができ、行と column は変更前の `slv_finance` と同じである。`slv_finance` は作られない (pytest)。
3. `transformation/`、`tests/`、`README.md`、`docs/references/` に、`slv_finance` と silver の旧 model 名 (`finance__transactions`、`finance__asset_snapshots`) が残っていない (`grep`)。gold 以降の例 (`gld_finance`、`finance__fct_transactions`) は domain の名前なので残ってよい。
4. data-modeling.md と naming.md が、silver の単位を source、統合を gold とし、最終更新日が 2026-12-06 になっている。
5. 実データの lake で、移行の手順で `slv_money_forward` を build でき、行数が bronze と一致し、`slv_finance` が消えている (人間が実行する)。
