# pytest を速くする設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-15) |
| 作成日 | 2026-12-15 |
| 規模 | 小さな変更 (1 branch) |
| feature | `faster-pytest` |
| 関連文書 | [Issue #48](https://github.com/soonraah/dozou/issues/48) / [pytest の rules](../../../.claude/rules/pytest.md) / [fixture の bronze の loader](2026-12-05-fixture-bronze-loader-design.md) |

## 目的

agent が session の最初と完了の確認で `bash init.sh` を待つ時間を減らす (Issue #48)。
2026-12-15 の計測では、init.sh 全体の約 7 分半のうち pytest (step 5、167 件) が 6 分 50 秒を占める。

遅いのは、dbt を使う `tests/transformation/test_*_build.py` の 34 件である。
各 test は、MoneyForward と Todoist の fixture を dlt で bronze に取り込み (`load_fixture_bronze`)、project 全体 (18 model) を `dbt build` する。
`test_todoist_silver_build.py` は、すでに `--select silver.todoist` で build を絞っている。

## 目標と非目標

目標は次のとおりである。

- pytest を並列に実行する。
- build の test ごとに、build する model と取り込む source を、その test が確かめる範囲に絞る。

次のものは対象にしない。

- build 済みの lake を複数の test で共有すること。`.claude/rules/pytest.md` の独立性の規則に関わるので、別に検討する。
- 時間のかかる test を init.sh で飛ばすこと。

反目標は次のとおりである。

- test を減らす、assert を緩める、並列で落ちる test を並列から外すか飛ばす。
- `.claude/rules/pytest.md` の規則 (function scope の `tmp_path` の下だけに書く、順序や他の test の結果に依存しない) を破る。

## Approaches

Issue #48 が方針を決めており、本人がこの設計を承認した (2026-12-15)。

- **並列化 (採用)**: pytest-xdist で worker の process に分ける。dbt-duckdb が class 変数に持つ DuckDB は process ごとに分かれ、各 test は `close_duckdb()` で閉じる。
- **build と取り込みの範囲を絞る (採用)**: dbt の parse は残るが、build する model と dlt の load が減る。
- build 済みの lake の共有: 最も速いが、非目標とした。

## 設計

### 並列化

- `pyproject.toml` の dev group に `pytest-xdist` を足す。
- `init.sh` の step 5 を `uv run --frozen pytest -n auto` にする。
- `addopts` には入れない。1 件だけを直接実行するときは、今までどおり直列で動く。

### 取り込む source の選択

- `load_fixture_bronze(lake_dir, work_dir, sources=("money_forward", "todoist"))` とし、`sources` に含む source だけを取り込む。
- 既定値は両方である。script として呼ぶとき (`throwaway_lake.sh` を通す `init.sh`、`dbt_yaml.sh`、`sqlfluff.sh`) は、今までどおり両方を取り込む。

### build の範囲

| test file | 取り込む source | build |
|---|---|---|
| `test_money_forward_silver_build.py` | `money_forward` | `--select silver.money_forward` |
| `test_finance_gold_build.py` | `money_forward` | `--select silver.money_forward gold.finance` |
| `test_todoist_silver_build.py` | `todoist` | `--select silver.todoist` (今のまま) |
| `test_dbt_project_build.py` | 両方 | 全体 (今のまま) |

test の件数と assert は変えない。変えるのは、`load_fixture_bronze` の引数と `dbt build` の `--select` だけである。

### 文書

- README.md と `docs/references/` には pytest の実行方法が書かれていないので、init.sh の comment に `-n auto` の理由を書く。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わり、step 5 の pytest が `-n auto` で全件通る。skip と並列からの除外はない。
2. `load_fixture_bronze` に `sources=("money_forward",)` を渡すと、`brz_money_forward` だけができ、`brz_todoist` はできない。既定では両方ができる (pytest)。
3. 上の表の 3 つの test file が、表の source だけを取り込み、表の範囲だけを build する。既存の test の件数と assert は変わらない。
4. 変更の前後で、同じ machine で init.sh 全体と step 5 の時間を測り、`claude-progress.md` に記録する。

## agent が決めたこと

- `-n auto` を `addopts` ではなく init.sh に書くこと。
- `sources` の名前を `money_forward` と `todoist` にすること。
- 2 の確認のために test を 1 件足すこと (件数は 1 件増える)。

## builder に任せること

- 2 の test を置く file と名前。
- 並列で落ちる test があった場合の直し方。
