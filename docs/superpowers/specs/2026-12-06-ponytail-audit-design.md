# ponytail audit の指摘を直す設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-06) |
| 作成日 | 2026-12-06 |
| 規模 | 小さな変更 (1 branch) |
| feature | `ponytail-audit` |
| 関連文書 | [Issue #25](https://github.com/soonraah/dozou/issues/25) / [ponytail の導入の設計](2026-12-06-ponytail-design.md) |

## 目的

Issue #25 は、ponytail を入れたときに今の構成に ponytail の指摘がないかを確かめ、あれば直すことを求めている。
repo 全体 (`.claude/worktrees/` を除く) に `/ponytail-audit` をかけたところ、Must fix は 0 件、Should fix は 4 件、Nice to have は 3 件だった。
この feature では、本人が選んだ指摘を直す。

## audit の指摘と扱い

番号は audit の report の番号である。扱いは本人が決めた (2026-12-06)。

| # | 指摘 | 扱い |
|---|---|---|
| 1 | 空の `ID` が `parse_files` の検証を通り、dlt の normalize で file 名も行番号もない error になる。新しい lake では `dozou.sqlite` が作られる | 直す |
| 2 | 使い捨ての lake を作る処理が `init.sh` の step 6 と `transformation/scripts/dbt_yaml.sh` にほぼ同じ形で書かれている | 直す |
| 3 | `tests/transformation/dbt_helpers.py` の `load_bronze` は `load_fixture_bronze` を呼ぶだけの wrapper である | 直す |
| 4 | `sqlfluff` と `sqlfluff-templater-dbt` が使われていない | 残す (本人の判断。使う予定がある) |
| 5 | lake を ATTACH する test の helper が ingestion と transformation に 1 つずつある | 見送り、`claude-progress.md` に記録する |
| 6 | `dbt init` が生成した説明の comment と空の directory が残っている | 直す |
| 7 | `classify_file` の `name = file_name` は不要な別名である | 直す |

## 目標と非目標

目標は、上の表で「直す」とした 1、2、3、6、7 を直すことである。

次のものは対象にしない。

- 4 と 5。
- audit の report で小さいとして外した 2 件 (既定の lake の path が 3 か所に書かれていること、同じ `ID` の行が重複すると 1 行にまとめられること)。

反目標は次のとおりである。

- 指摘を直すために、test、pre-commit の check、過去の spec の完了基準を緩めたり削ったりする。2 と 3 で `init.sh` と `tests/` を変えることは、本人が指摘を選んだことで了承を得ている (2026-12-06)。
- 振る舞いを変える。1 以外は、読む量を減らすだけの変更にする。

## Approaches

2 の重複のまとめ方として、次の 3 つを考えた。

- A: 共通の部分を `transformation/scripts/` の下の小さな shell file に移し、`init.sh` と `dbt_yaml.sh` の両方から `source` する。採用した (私の判断)。重複が 1 か所になり、2 つの script の外から見た振る舞いは変わらない。
- B: `init.sh` の step 6 から `dbt_yaml.sh` を呼ぶ。`dbt_yaml.sh` が unit test を実行するようになり、「YAML の check」という役割が崩れる。
- C: 重複を残し、comment で互いを指す。2 か所を同時に直す必要は残るので、指摘を直したことにならない。

1、3、6、7 は直し方が 1 つに決まるので、案は立てていない。

## 設計

### 1. 空の ID

- `ingestion/money_forward.py` に、空の文字列なら `ValueError` を出す ID 用の converter を足し、`TRANSACTION_COLUMNS` の `ID` に使う。
- `_column_hints` の型の表に、その converter を `"text"` として加える。
- `_parse_rows` が error を `MoneyForwardFormatError` に包むので、message には file 名、行番号、列名 `ID` が入る。
- `tests/ingestion/test_money_forward_parse.py` に test を 1 件足す。

### 2. 使い捨ての lake

- 共通の部分は、`tmp/` の下に `mktemp -d` で lake を作り、EXIT の trap で消し、signal の trap を張り、`DOZOU_LAKE_DIR` を export し、fixture の bronze を load して、`dbt run --empty` を実行するところまでである。
- lake の名前の prefix と dbt の引数は、呼ぶ側が渡す。`dbt_yaml.sh` だけが設定する `DBT_TARGET_PATH` と `DBT_LOG_PATH` は、`dbt_yaml.sh` に残す。
- file 名と、引数の受け渡し方は builder に任せる。

### 3. `load_bronze`

- `dbt_helpers.load_bronze` を削り、呼んでいる 2 つの test file は `tests.transformation.load_fixture_bronze` の `load_fixture_bronze` を直接 import する。
- test の本体は、呼ぶ関数の名前のほかは変えない。

### 6. `dbt init` の残り

- `transformation/dbt_project.yml` から、`dbt init` が生成した説明の comment を削る。
- 空の `analyses/`、`seeds/`、`snapshots/`、`tests/` とその `.gitkeep` を削る。これらの directory を指す `*-paths` の設定は、dbt の既定と同じなので削る。

### 7. `classify_file`

- `name = file_name` を削り、引数をそのまま使う。

## 完了基準

1. `bash init.sh` が exit 0 で終わる。
2. `ID` が空の行を含む家計簿の file を渡すと、`parse_files` が `MoneyForwardFormatError` を出し、message に file 名、行番号、`ID` が入る。これを確かめる test が通る。
3. 使い捨ての lake を作る処理が 1 つの file にだけ書かれ、`init.sh` と `dbt_yaml.sh` がそれを使う。`bash init.sh` と `bash transformation/scripts/dbt_yaml.sh check` は、成功したときも失敗したときも `tmp/` に lake を残さない (`ls tmp | grep -c lake` = 0)。
4. `grep -rn "load_bronze\b" tests` が何も出さない。`git diff main -- tests/transformation` で test の本体が変わっているのは、呼ぶ関数の名前だけである。
5. `transformation/dbt_project.yml` に `dbt init` の comment がなく、`transformation/` に空の `analyses/`、`seeds/`、`snapshots/`、`tests/` がない。
6. `classify_file` に `name = file_name` がない。
7. `claude-progress.md` に、audit の結果の要約と、4 を残す理由、5 を見送る理由が書かれている。
