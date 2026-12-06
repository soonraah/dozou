# SQLFluff の導入の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-06) |
| 作成日 | 2026-12-06 |
| 規模 | 小さな変更 (1 branch) |
| feature | `sqlfluff` |
| 関連文書 | [Issue #24](https://github.com/soonraah/dozou/issues/24) / [ponytail audit の設計](2026-12-06-ponytail-audit-design.md) (`sqlfluff` を残した経緯) |

## 目的

Issue #24 は、SQLFluff で dbt model の SQL を lint し、pre-commit で実行することを求めている。
本人の狙いは、SQL の書き方に統一性を持たせ、表記揺れを揃えることである。
予約語は小文字に揃える。

## 目標と非目標

目標は次のとおりである。

- `transformation/models/` の SQL を、commit のたびに SQLFluff で lint する。
- 予約語、関数名、識別子、literal (`null`、`true` など)、型名を小文字に揃える。
- 今ある model の違反を直し、`bash init.sh` が通る状態にする。

次のものは対象にしない。

- `transformation/macros/` の SQL。`dbt` templater は macro の file を dbt の node でないとして lint しない (scratchpad で確かめた)。
- hook で自動で直すこと (`sqlfluff fix`)。hook は check だけにし、直す command は README に書く。
- dbt の `target/`、`logs/` の下の SQL。

反目標は次のとおりである。

- lint のために実データの lake を開く、または作る。
- 違反を消すために、rule を広く外す。外すときは、場所と理由を書いて最小の範囲にとどめる。

## Approaches

本人が A を選んだ (2026-12-06)。

- A: `dbt` templater で lint する。dbt が compile した SQL に対して lint するので、`ref`、`source`、自前の macro が本番と同じように展開される。すでに dev 依存にある `sqlfluff-templater-dbt` を使う。profile は `DOZOU_LAKE_DIR` が未設定だと実データの lake を指すので、hook では `tmp/` の下を指す。1 回に 4 秒ほどかかり、`transformation/target/` に parse の結果を書く。
- B: `jinja` templater (`apply_dbt_builtins`) で lint する。dbt も lake も使わないが、`ref`、`source`、macro は仮の値で展開する。`sqlfluff-templater-dbt` は不要になる。
- C: A か B に加え、hook で `sqlfluff fix` を実行して自動で直す。commit のたびに file が書き換わり、他の hook (check だけ) とも揃わないので採らない。

## 設計

### 設定

- repo の root に `.sqlfluff` を置く。
  - `dialect = duckdb`、`templater = dbt`、`max_line_length = 120` (black の `line-length` に合わせる。私の判断)。
  - `[sqlfluff:templater:dbt]` で `project_dir` と `profiles_dir` を `transformation` にする。
  - capitalisation の rule (`CP01` から `CP05`) を、すべて小文字にする設定にする。
  - それ以外の rule は SQLFluff の既定のまま有効にする。

### pre-commit の hook

- `.pre-commit-config.yaml` に、`uv run --frozen sqlfluff lint` を実行する local の hook `sqlfluff` を足す。他の hook と同じく、uv.lock で固定した version を使い、network に触れない。
- 対象は `^transformation/models/.*\.sql$` に絞る。
- `DOZOU_LAKE_DIR` を `tmp/` の下の path に向けて実行する。実データの lake は開かない。scratchpad で試したときは、lint の後も指した directory に何も作られなかった。向け方 (entry に書くか、小さな script にするか) は builder に任せる。
- dbt templater は `transformation/target/` に書くので、`require_serial: true` にする。

### 今ある違反

既定の rule と上の設定で、`transformation/models/silver/sample/sample__examples.sql` に 2 件の違反がある (scratchpad で確かめた)。ほかの model には違反がない。

- `AL05` (使っていない alias `t`): `i` を `t.i` と修飾して直す。
- `RF04` (予約語 `label` を identifier に使う): sample の列名は test と unit test が使っているので、列名は変えず、その行に `-- noqa: RF04` と理由を書く (私の判断)。

### 文書

- README の `## dbt` に、lint と修正の command を書く節を足す。手で実行するときも `DOZOU_LAKE_DIR` を `tmp/` の下に向ける。
- `AGENTS.md` の表の `.pre-commit-config.yaml` の行に SQLFluff を足す。

## 追記: dbt templater の衝突 (2026-12-06)

branch 全体の review で、`templater = dbt` が `sqlfluff-templater-dbt` ではなく、dbt-osmosis の依存の `dbt-core-interface` の templater に解決されていることがわかった。
どちらも `dbt` という名前で sqlfluff に登録され、SQLFluff はどちらを使うかを選ぶ手段を持たず、勝つ側は `.venv` の中の file の並び順で決まる。
調査の report は `tmp/research/reports/` に置いた (git の管理外)。
本人は、package と増分の model を入れる見込みがあるので dbt templater を保ち、調査の推奨案で直すと決めた (2026-12-06)。

- `dbt-osmosis` を `dev` group から、default でない `yaml` group に移す。`transformation/scripts/dbt_yaml.sh` は dbt-osmosis を `UV_PROJECT_ENVIRONMENT=.venv-yaml uv run --frozen --no-default-groups --group yaml` で実行する。main の `.venv` には `dbt-core-interface` が入らない。`uv.lock` は 1 つのままである。
- `.venv-yaml/` は `.gitignore` に足す。
- 公式の templater は compile のときに profile の lake を ATTACH する (`DOZOU_LAKE_DIR` の directory がないと失敗する)。そのため、hook は `transformation/scripts/throwaway_lake.sh` の `throwaway_lake_create` で `tmp/` の下に使い捨ての lake を作って lint し、終わったら消す。小さな script `transformation/scripts/sqlfluff.sh` にまとめ、README の手での実行もこの script を使う。上の「lint の後も何も作られなかった」は、`dbt-core-interface` の templater での観察だった。
- `/ponytail-review` の指摘を受け、hook は毎回 `transformation/models` 全体を lint し (`pass_filenames: false`)、`.sqlfluff`、`pyproject.toml`、`uv.lock`、lint の script が変わった commit でも動く。

## 完了基準

1. `bash init.sh` が exit 0 で終わり、step 4 に SQLFluff の hook が `Passed` と出る。
2. `uv run --frozen pre-commit run sqlfluff --all-files` が、`transformation/models/` の SQL に次の変更を入れると exit 1 になる。どれも確かめた後に戻す。
   1. 予約語を大文字にする (`select` を `SELECT` にする)。
   2. 関数名を大文字にする (`max` を `MAX` にする)。
   3. 121 文字の行を足す。
3. 2 の実行と 1 の後に、`tmp/` に lint の lake が残っていない (`ls tmp | grep -c lake` = 0)。実データの lake は開かない (追記で変更。最初の版は「lake が作られない」だった)。
4. model 以外の file (README.md など) だけを渡すと、hook は `Skipped` になる。
5. README に lint と修正の command があり、書いたとおりに実行すると lint が exit 0 で終わる。
6. `AGENTS.md` の表の `.pre-commit-config.yaml` の行に SQLFluff がある。
7. 追記: lint で使われる templater が `sqlfluff_templater_dbt` の `DbtTemplater` であることを確かめる test が通る。main の `.venv` に `dbt-core-interface` が入っていない。
8. 追記: `bash transformation/scripts/dbt_yaml.sh check` が、`.venv-yaml` の dbt-osmosis で exit 0 になる。
