# fixture の bronze の取り込みの設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-05) |
| 作成日 | 2026-12-05 |
| 規模 | 小さな変更 (1 branch) |
| feature | `fixture-bronze-loader` |
| 関連文書 | [2026-12-05-mf-silver-design.md](2026-12-05-mf-silver-design.md) / [dlt docs: secrets.toml and config.toml](https://dlthub.com/docs/general-usage/credentials/setup) |

## 目的

mf-silver の review で残した Minor の 2 件を片づける (本人の判断、2026-12-05)。

- 使い捨ての lake に fixture の CSV (`tests/fixtures/money_forward/`) を bronze として取り込む code が、`init.sh` の step 6 と README の `### unit test` の block の `python -c` に重複し、pytest の `tests/transformation/dbt_helpers.py` の `load_bronze` にもある。
- step 6 と README の block は repo の root で dlt を実行するので、dlt が repo の `.dlt/config.toml` と `.dlt/secrets.toml` を読む。明示した引数が優先されるので実データの lake には届かないが、`secrets.toml` が壊れていると step 6 が失敗する。

## 目標と非目標

目標は次のとおりである。

- 取り込みの code を `tests/transformation/load_fixture_bronze.py` の 1 か所にまとめ、`init.sh`、README、`load_bronze` から使う。
- script として実行したとき、dlt に repo の `.dlt/` を読ませず、telemetry を止める。

次のものは対象にしない。

- home の `~/.dlt/` (`config.toml`、`secrets.toml`)。dlt は作業 directory の `.dlt/` に加えてこれも読むので、壊れていれば step 6 は失敗し続ける。今回は repo の `.dlt/` だけを切り離す (私の提案、承認済み)。
- 既存の test と assert の変更。`load_bronze` は signature を変えず、中身だけを新しい関数に任せる。
- `init.sh` と README の block の、取り込みの行以外 (subshell、`trap`、`mktemp`、dbt の command)。

反目標は次のとおりである。

- script が実データの lake (`~/.local/share/dozou/`) や `~/.dlt/pipelines/` に書き込む。
- script が repo の作業 directory に何かを残す。

## 調べたこと

- dlt の docs (`search_docs` と、llms.txt から辿った credentials/setup、running-in-production/running、deploy-with-airflow-composer) には `DLT_PROJECT_DIR` の記述がない。credentials/setup は「TOML の provider は作業 directory からの相対で `.dlt` を探す」と書き、ほかには `~/.dlt/` を挙げる。
- repo の dlt 1.32.0 の `dlt/common/runtime/run_context.py` では、`DLT_PROJECT_DIR` が `run_dir` を上書きし、`settings_dir` (`.dlt`) がその下になる。provider は最初に作られたときの `settings_dir` を使う。
- scratchpad で、構文の壊れた `.dlt/secrets.toml` を置いた directory を作業 directory にして実行した (2026-12-05)。今の `python -c` は `TomlProviderReadException` で exit 1 になった。`DLT_PROJECT_DIR` を lake に向けると exit 0 になった。

## Approaches

- **A. script の中で作業 directory を lake に移す (採用)**: docs に書かれた挙動 (`.dlt` は作業 directory から探す) だけに頼る。script の process の中だけで移すので、呼び出す shell には影響しない。
- B. `DLT_PROJECT_DIR` に lake を設定する: 作業 directory は変わらないが、docs にない変数に頼るので、dlt の version up で黙って効かなくなるおそれがある。

本人が A を選んだ (2026-12-05)。

## 設計

### script

```text
uv run python tests/transformation/load_fixture_bronze.py <lake_dir>
```

- 関数 `load_fixture_bronze(lake_dir, work_dir)` が取り込みの唯一の code である。fixture を `work_dir/inbox` に copy し、`ingestion.money_forward.run()` で `lake_dir` の bronze に取り込み、dlt の pipeline の state を `work_dir/pipelines` に置く。今の `load_bronze` の中身を移したものである。
- script として実行したときは、`lake_dir` を作り、次の順に処理してから `load_fixture_bronze(lake_dir, lake_dir)` を呼ぶ。pipelines_dir は `<lake_dir>/pipelines` になる。
  1. `RUNTIME__DLTHUB_TELEMETRY=false` を設定する (repo の `.dlt/config.toml` の代わり)。
  2. 作業 directory を `lake_dir` に移す。
  3. repo の root を `sys.path` に足す (file の path で起動すると `tests/transformation/` しか入らないため)。
- 1 と 2 は dlt が設定を初めて読む前に済ませる必要があるので、`ingestion` と fixture の import は関数の中で行う (私の判断)。環境変数と作業 directory は script の process の中だけで変え、pytest から関数を呼ぶときには変えない。pytest では `dbt_env` がすでに作業 directory を `tmp_path` に移しており、telemetry は `tests/conftest.py` が止めている。
- 引数が 1 つでないときは usage を stderr に出し、exit 2 で終わる (私の判断)。

### 呼び出し元

- `init.sh` の step 6 と README の block: `python -c '...'` の行を `uv run [--frozen] python tests/transformation/load_fixture_bronze.py "<lake>"` に置き換える。
- `tests/transformation/dbt_helpers.py` の `load_bronze(lake_dir, work_dir)`: `load_fixture_bronze(lake_dir, work_dir)` を呼ぶだけにする。

### test

`tests/transformation/test_load_fixture_bronze_script.py` を足す。
script を `sys.executable` の subprocess で実行し、作業 directory は `tmp_path` の下、`HOME` も `tmp_path` の下にする (`~/.dlt/` に触れないため)。

## 完了基準

1. `bash init.sh` が exit 0 で終わり、step 6 の出力に unit test の `PASS=2` がある。`tmp/` の下に lake が残らない。
2. script を実行すると、`<lake_dir>` の bronze に `load_bronze` と同じ行が入り、dlt の pipeline の state が `<lake_dir>/pipelines/` にできる (pytest)。
3. 構文の壊れた `.dlt/secrets.toml` がある directory を作業 directory にしても、script は exit 0 で終わり、bronze に行が入る (pytest)。比較として、今の `python -c` は同じ条件で exit 1 になる (調べたことに記録済み)。
4. fixture を dbt の lake の bronze に取り込む code (`ingestion.money_forward` の `run` の呼び出し) が、`init.sh`、README.md、`tests/transformation/` の中で `tests/transformation/load_fixture_bronze.py` だけにある。ingestion 自体の test (`tests/ingestion/`) の `run` の呼び出しは対象にしない (本人の承認、2026-12-05)。既存の test file (`tests/**/test_*.py`) は変わっていない。
5. README.md の `### unit test` の block をそのまま実行すると、unit test が PASS し、lake と `DOZOU_LAKE_DIR` が残らない。
