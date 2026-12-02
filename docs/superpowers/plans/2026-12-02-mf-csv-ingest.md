# MoneyForward の CSV を bronze に取り込む Implementation Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** MoneyForward の家計簿と資産推移の CSV を、dlt で local の DuckLake (`dozou.brz_money_forward`) に取り込む。取り込みは冪等にし、家計簿で消えた明細は bronze からも消す。

**Architecture:** `ingestion/money_forward.py` に、CSV を検証して行に変換する純粋な関数と、dlt の source を置く。dlt の `filesystem` source で file を列挙し、標準の `csv` module で読む。destination は `ducklake` (sqlite catalog) で、書き込みは `merge` の `delete-insert` とする。test は pytest の `tmp_path` に DuckLake を作り、架空の fixture で回す。

**Tech Stack:** uv、dlt 1.32.0 (`ducklake` destination、`filesystem` source)、DuckDB 1.5.6、pytest

**Spec:** [docs/superpowers/specs/2026-12-02-mf-csv-ingest-design.md](../specs/2026-12-02-mf-csv-ingest-design.md)

## Global Constraints

- agent は MoneyForward の実データを読まない。`tmp/data/sample/money_forward/` のサンプルも実データとして扱い、開かない。`~/.local/share/dozou/` も読まない。
- fixture の値はすべて架空にする。サンプルや実データから写さない。
- test は `tmp_path` の中だけに書く。dlt の pipeline の作業 directory (`pipelines_dir`) も `tmp_path` に向け、`~/.dlt/pipelines/` を汚さない。
- repo に home directory の絶対 path を書かない。
- pandas を依存に入れない。
- `.claude/settings.json` は agent が編集しない。sandbox で止まったら、作業を止めて人間に依頼し、Interventions に `permission` として記録する。
- spike の code は scratchpad に置き、commit しない。
- commit message は Conventional Commits にし、末尾に `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` を付ける。

## 事前に確かめたこと (2026-12-02)

- 手元の dlt は 1.32.0 で、`dlt/destinations/impl/ducklake/` がある。METADATA に `Provides-Extra: ducklake` がある。
- `ducklake` の capabilities は DuckDB のものを引き継ぎ、DuckDB の `supported_merge_strategies` には `delete-insert` が含まれる。ただし `primary_key` と `merge_key` を併用したときの削除の条件は、実際に動かして確かめていない。
- dlt は sqlite の catalog を `ATTACH 'ducklake:<catalog の path>' AS <name> (DATA_PATH '...', META_TYPE 'sqlite', ...)` の形で開く。spec の完了基準 3 にある `ducklake:sqlite:<catalog>` の形が通らない場合は、この形で確かめてよい (素の DuckDB から開けることを確かめる、という意図は同じである)。
- DuckDB の extension は `~/.duckdb/extensions/` に `encodings` しかない。`ducklake` と `sqlite` の extension は、初回に download が要る見込みである。

## Review Focus

- `primary_key` と `merge_key` を併用した `delete-insert` が、spec どおりに「その月の行をすべて消してから入れる」になるか。ここが崩れると、削除の伝播が成り立たない。(Task 2、Task 5)
- 検証の失敗で run を止めたとき、本当に何も load されないか。dlt は extract で例外が出れば load に進まないはずだが、test で確かめる。(Task 4、Task 5)
- macOS の file 名は NFD になることがある。`収入・支出詳細_*.csv` の glob が NFD の file 名に当たらないおそれがあるため、file 名は NFC に正規化してから照合する。(Task 4)
- 全行が空の `memo` 列が、型の hint によって作られるか。(Task 5)
- DuckDB の extension の download と、`~/.duckdb/` への書き込みが sandbox で止まらないか。(Task 2)

---

### Task 1: 依存関係

**Files:**

- Modify: `pyproject.toml`、`uv.lock`

- [ ] `pyproject.toml` の `dlt[duckdb]>=1.32.0` を `dlt[ducklake]>=1.32.0` に変え、`uv lock` と `uv sync` を実行する。
- [ ] `uv tree --frozen | grep -ci pandas` が 0 であることを確かめる。0 でなければ (extra が pandas を引き込むなら)、作業を止めて人間に相談する。
- [ ] `bash init.sh` を通し、commit する。

### Task 2: spike (commit しない)

**Files:**

- Create: scratchpad の `spike_ducklake_merge.py`

`tmp_path` 相当の scratchpad の directory に DuckLake を作り、次を確かめる。

- [ ] `primary_key="id"`、`merge_key="source_month"`、`write_disposition={"disposition": "merge", "strategy": "delete-insert"}` の resource で、2 か月分の行を load する。
- [ ] 一方の月から 1 行を消し、別の 1 行の値を変えて、その月の行だけを load し直す。消した行が消え、変えた行が新しい値になり、もう一方の月の行が残ることを確かめる。
- [ ] 全行が `None` の列に `data_type: text` の hint を付けると、列が作られることを確かめる。
- [ ] dlt を使わずに、`duckdb` の Python API で DuckLake を `ATTACH` し、`SELECT count(*)` が通ることを確かめる。通った `ATTACH` の書き方を記録する。
- [ ] extension の download や `~/.duckdb/` への書き込みが sandbox で止まったら、作業を止めて人間に依頼する。
- [ ] 結果を `claude-progress.md` の Decisions に書けるよう、メモしておく。

**分岐:** 削除の伝播が spec どおりに動かない場合は、ここで作業を止める。本人に結果を示し、spec の逃げ道 (destination を普通の DuckDB にする) に切り替えるかを相談する。

### Task 3: fixture

**Files:**

- Create: `tests/fixtures/money_forward/収入・支出詳細_2026-01-01_2026-01-31.csv`
- Create: `tests/fixtures/money_forward/収入・支出詳細_2026-02-01_2026-02-28.csv`
- Create: `tests/fixtures/money_forward/資産推移月次.csv`

- [ ] 3 つの file を、spec の「入力」の表のヘッダーで、cp932、LF、BOM なしで作る。値はすべて架空にする。
- [ ] 家計簿は 1 か月あたり 3〜5 行とし、`計算対象` と `振替` に `0` と `1` の両方、負と正の金額、全行が空の `メモ`、cp932 でしか表せない文字 (例: `①`) を含める。
- [ ] 資産推移は月末の行と日次の行を混ぜ、5〜8 行にする。
- [ ] 失敗の場合の file (ヘッダーの違い、期間外の日付、期間の不正、同じ月の重複) は fixture にせず、test の中で `tmp_path` に正しい fixture を写してから書き換えて作る。

### Task 4: 検証と変換の関数 (TDD)

**Files:**

- Create: `ingestion/__init__.py` (必要なら)、`ingestion/money_forward.py`
- Create: `tests/test_money_forward_parse.py`

先に test を書き、失敗を確かめてから実装する。dlt を使わない純粋な関数として切り出す。

- [ ] file 名 (NFC と NFD の両方) から、種類 (家計簿か資産推移か) と、家計簿なら期間を取り出す。期間が暦の 1 か月ちょうどでなければ失敗する。
- [ ] ヘッダーが期待と完全に一致しなければ失敗する (列の過不足、名前の違い、順序の違い)。
- [ ] 1 行を、spec の表の列名と型の dict に変換する。`日付` は `date`、金額は `int`、`計算対象` と `振替` は `0` と `1` だけを `bool` にし、空文字は `None` にする。変換できない値は、file 名と行番号を含む例外にする。
- [ ] 家計簿の行の `date` が file 名の期間の外なら失敗する。
- [ ] 同じ月の家計簿の file が 2 つあれば失敗する。
- [ ] `source_month` (期間の開始日) と `_source_file_name` (NFC) を行に足す。
- [ ] test を通し、commit する。

### Task 5: dlt の source と pipeline (TDD)

**Files:**

- Modify: `ingestion/money_forward.py`
- Create: `tests/test_money_forward_pipeline.py`、`tests/conftest.py`

- [ ] `conftest.py` に、`tmp_path` に入力の directory、DuckLake (`ducklake_name="dozou"`、sqlite の catalog と data)、`pipelines_dir` を用意する fixture を書く。
- [ ] spec の完了基準 2.1〜2.7 と 3 を、1 つずつ test にする。2.5〜2.7 では、失敗のあとに table の行数が変わらないことも確かめる。
- [ ] `run(bucket_url, lake_dir, pipelines_dir=None)` のような入口の関数を実装する。pipeline 名は `dozou_money_forward`、dataset は `brz_money_forward`、table は `transactions` と `asset_snapshots` にする。
- [ ] 読み先のすべての file を先に検証し終えてから、行を yield する。1 つでも失敗があれば、何も yield せずに例外を投げる。
- [ ] 列は spec の表のとおりに `columns` の hint で型を固定する。`transactions` は `primary_key="id"`、`merge_key="source_month"`、`asset_snapshots` は `primary_key="date"` とし、どちらも `delete-insert` にする。
- [ ] test を通し、commit する。

### Task 6: 実行の入口と config

**Files:**

- Modify: `ingestion/money_forward.py`、`.dlt/config.toml`

- [ ] `uv run python ingestion/money_forward.py` で動く `main` を書く。DuckLake の置き場所の既定は `Path.home() / ".local/share/dozou"` とし、環境変数で上書きできるようにする。
- [ ] CSV の読み先 (`bucket_url`) は、`.dlt/config.toml` か環境変数で指定する。repo には home の絶対 path を書かない。未設定なら、設定の仕方を示す error message で止める。
- [ ] 本人向けの実行手順 (読み先の指定の仕方と command) を、`ingestion/money_forward.py` の docstring か `README.md` に書く。
- [ ] `bash init.sh` を通し、commit する。

### Task 7: AGENTS.md

**Files:**

- Modify: `AGENTS.md`

- [ ] プロジェクト構成の表に `ingestion/` (dlt の pipeline) と `tests/` (pytest と fixture) を足す。
- [ ] `bash init.sh` を通し、commit する。

### Task 8: 検証と記録

- [ ] 完了基準 1、2、3、5 を実行し、command と結果を記録する。
- [ ] 本人に、実データでの 1 回の実行と行数の確認 (完了基準 4) を依頼する。確認に使う SQL と、CSV の行数を数える command を添える。
- [ ] すべて満たしたら、`feature_list.json` の `mf-csv-ingest` に `evidence` と `testedAt` を書き、`status` を `pass` にする。
- [ ] `claude-progress.md` に session の entry を書く。Interventions には、この session での人間の判断 (scope、置き場所、削除の伝播、資産推移の merge、spec の承認など) を漏れなく書く。
- [ ] push して PR を作る。
