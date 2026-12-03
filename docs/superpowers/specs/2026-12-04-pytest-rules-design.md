# pytest の rules の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-04) |
| 作成日 | 2026-12-04 |
| 規模 | 小さな変更 (1 branch) |
| feature | `pytest-rules` |
| 関連文書 | [AGENTS.md](../../../AGENTS.md) / [2026-12-02-mf-csv-ingest-design.md](2026-12-02-mf-csv-ingest-design.md) |

## 目的

`mf-csv-ingest` で書いた pytest の test は、関数名の書き方がばらばらで、準備・実行・確認の区切りも書かれていない。
定数と helper は file ごとに重複しており、class でまとめるかどうかも file によって違う。
pytest の test の書き方を rules として決め、agent が test を書くときに必ず読む場所に置く。
既存の test もその rules に合わせる。

## 目標と非目標

目標は次のとおりである。

- pytest の rules を、Claude Code の rules (`.claude/rules/` の下の md) として置く。AGENTS.md には書かない (本人の判断)。
- 既存の test 31 件 (27 関数) を rules に合わせる。file を移し、class でまとめ、関数名を変え、完了基準の marker を付け、Given/When/Then の comment を足し、重複した定数と helper を共通の module にまとめる。

次のものは対象にしない。

- test の本体 (code と assert) の変更。本体には comment の行だけを足す。
- 承認された spec のすべての完了基準に、marker の付いた test があることを自動で検査する仕組み。marker はその土台になるが、検査は別の feature で作る。
- 速い test と遅い test の区別 (marker、directory)。今は 31 件で約 30 秒なので分けない (本人が選択、2026-12-04)。
- 過去の spec、plan、`claude-progress.md`、`feature_list.json` の evidence の書き換え。

## rules

決めた内容は次のとおりである。
括弧内は既存の test の例である。

### file の置き方

- test file は、`tests/` の下に source の directory の階層を写して置く (本人が選択、2026-12-04)。`ingestion/money_forward.py` の test は `tests/ingestion/` に置く。
- file 名は `test_<module>_<観点>.py` とする。観点は、純粋な関数の test (`parse`) と pipeline の実行の test (`pipeline`) などである。
- test の directory には `__init__.py` を置かない。`tests/ingestion/__init__.py` があると、pytest が `ingestion` という名前の package として import し、本物の `ingestion` package を隠すおそれがある。
- 架空の値の入力 file は `tests/fixtures/<source>/` に置く (今の場所のまま)。

### class

- test は常に class でまとめる (本人が選択、2026-12-04)。class 名は `Test<Subject>` とし、`<Subject>` は test の対象 (関数、pipeline の run など) である (`TestClassifyFile`、`TestRun`)。
- 関数名では主語を繰り返さない。

### fixture、helper、定数の置き場所

- pytest の fixture は `conftest.py` に置く。すべての test に効くもの (dlt の telemetry を止める autouse fixture) は `tests/conftest.py`、特定の source のもの (`lake_env`) はその directory の `conftest.py` に置く。
- 複数の test file で使う定数と helper は、同じ directory の共通の module (`tests/ingestion/money_forward_helpers.py`) に置き、test file から import する。
- 1 つの test file でしか使わない定数と helper は、その file の先頭に置く。
- 同じ定数や helper を複数の file に書かない (本人が選択、2026-12-04)。

### test file の中の並べ方

- 次の順に並べる (本人が選択、2026-12-04)。
  1. module docstring。何を test するかを書く。
  2. import。
  3. 定数。
  4. helper。
  5. test の class。
- class の中では、`criterion` marker を付けた test を先に、spec ごとに完了基準の順に並べ、marker のない test をその後に並べる。

### 関数名

形式は `test_<BEHAVIOR>[_when_<CONDITION>]` とする (本人が選択、2026-12-04)。

- `<BEHAVIOR>` は、class の対象を主語にした動詞句で書く。三人称単数の動詞で始める (`rejects_...`、`loads_...`、`fails_without_loading`)。
- `_when_<CONDITION>` は、前提の条件があるときだけ付ける。
- 本人の当初案の `test_it_should_<BEHAVIOR>_when_<CONDITION>` は採らない。`it_should` はすべての test に付くだけで情報を足さず、名前を長くするためである。
- 完了基準の番号を名前に入れない。spec との対応は、次の `criterion` marker で表す。
- `def` の行が black の行長 (`pyproject.toml` の `[tool.black]` の `line-length`) を超えない長さにする。rules には数字を書かない。

### 完了基準との対応

- spec の完了基準そのものを確かめる test には、`@pytest.mark.criterion("<feature id>", "<番号>")` を付ける (本人が選択、2026-12-04)。例: `@pytest.mark.criterion("mf-csv-ingest", "2.3")`。
- `<feature id>` は `feature_list.json` の `id` である。spec の path は `feature_list.json` から引ける。
- 1 つの test が複数の完了基準を確かめるときは、marker を重ねて付ける。1 つの完了基準を複数の test で確かめてもよい。
- 完了基準の前提になる規則を確かめる補助的な test (純粋な関数の test など) には付けない。
- 後の feature で振る舞いが変わったときは、関数名ではなく marker を付け替えるか足す。古い spec の marker を外すかどうかは、その振る舞いがまだ古い完了基準を満たすかで決める。
- 名前に番号を入れない理由は次のとおりである。番号は 1 つの spec の中でしか意味を持たず、複数の spec が同じ file を触ると衝突する。test と完了基準は多対多になるが、名前には 1 つしか書けない。振る舞いが変わるたびに名前を変えることになり、evidence の参照が切れる。

### 1 つの test で確かめること

- 1 つの test では 1 つの振る舞いを確かめる。その振る舞いを確かめるための assert は複数あってよい (本人が選択、2026-12-04)。例: 完了基準 2.3 の test は、消した行が消えること、変えた行が新しい値になること、他の月の行が変わらないことを 1 つの振る舞いとして確かめる。
- 入力だけが違う case は `pytest.mark.parametrize` にまとめ、各 case に何が違うのかを comment で書く。

### Given / When / Then

- test の本体を `# Given`、`# When`、`# Then` の comment で区切る (本人が選択、2026-12-04)。
- すべての test に付ける。短い test にも付ける (本人が選択、2026-12-04)。
- 準備がない test では `# Given` を省く。
- 実行と確認が 1 つの文にまとまる場合 (`assert f(x) == y`、`with pytest.raises(...): f(x)`) は、その文の前に `# When / Then` と書く。
- 前提を作るための load (例: 取り込み直しの test の最初の `load`) は Given に含める。
- 区切りの comment の前には空行を入れる (本体の先頭を除く)。実装時に足し、本人が承認した (2026-12-04)。

### 失敗の確かめ方

- 例外は `pytest.raises(<型>, match=...)` で、型と message の両方を確かめる。
- 失敗したときに状態が変わらないことを、振る舞いの一部として確かめる (lake の行数と値が run の前後で同じ、lake の directory が作られない)。

### 独立性と外部への依存

- 各 test は、function scope の `tmp_path` の下だけに書き、他の test の結果と実行の順序に依存しない。
- network、実データ (`tmp/data/`、`~/.local/share/dozou/`)、`.dlt/secrets.toml` に触れない。
- dlt の telemetry は test 中も止める (`tests/conftest.py` の autouse fixture)。
- dlt、DuckDB、DuckLake は mock せず、`tmp_path` に本物を作って動かす (本人が選択、2026-12-04)。mock は network や cloud (将来の S3 など) に限る。
- 検証や変換の規則は純粋な関数の test で確かめ、pipeline の test は load の振る舞い (書き込み、削除の伝播、失敗時に変わらないこと) に絞る。

### fixture の入力

- 入力は `tests/fixtures/` の架空の値で作る。実データを写さない。
- 変形した入力 (列を足す、値を変える、行を消す) は、test の中で fixture から helper (`edit`、`rewrite`、`drop_line`) で作る。変形した file を fixture として増やさない。

## 設計

### rules の置き場所と読み込み

rules は `.claude/rules/pytest.md` に置く。
file 名に tool の名前を入れ、pytest の rules であることが分かるようにする (本人が選択、2026-12-04)。
dbt project を追加すると dbt の unit test ができるが、書き方が pytest と異なるので、rules は別の file (例: `.claude/rules/dbt-tests.md`) に置く。

公式の docs (<https://code.claude.com/docs/en/memory>) で次を確かめた。

- `.claude/rules/` の `.md` は、`paths` の frontmatter がなければ session の起動時に、`.claude/CLAUDE.md` と同じ優先度で読み込まれる。
- `.claude/rules/` は、AGENTS.md を読むかどうかの判定 (CLAUDE.md の有無) に数えられず、AGENTS.md と並んで読み込まれる。つまり、この repo の構成 (AGENTS.md があり、CLAUDE.md を作らない) でも読み込まれる。
- `paths` の frontmatter を付けると、一致する file を Read/Write/Edit したときだけ読み込まれる。

`paths` は付けず、常に読み込む (本人が承認、2026-12-04)。理由は次のとおりである。

- path-scoped にすると、新しい test file を初めて Write するときや、Bash で file を書くときに、rule が context にない。
- frontmatter の `---` と YAML の list は、pre-commit の pymarkdown で MD041、MD032、MD007 に引っかかる (scratchpad で確かめた)。避けるには pymarkdown の設定を変える必要がある。
- rules は 1 file に収まる長さなので、常に読み込んでも context の負担は小さい。

AGENTS.md の構成表に `.claude/rules/` の行を足し、`tests/` の行の説明を新しい構成に合わせる。

### marker の登録

`pyproject.toml` の `[tool.pytest.ini_options]` に次を足す。

```toml
addopts = ["--strict-markers"]
markers = [
    "criterion(feature, number): the test verifies this completion criterion of the feature's spec",
]
```

`--strict-markers` は、登録していない marker (綴りの誤りなど) を error にする。
pytest の `-m` は marker の引数で絞れないが、`-m criterion` で marker の付いた test を集められる。

### 移したあとの構成

```text
tests/
  conftest.py                      # no_dlt_telemetry (autouse)
  fixtures/money_forward/          # 変更なし
  ingestion/
    conftest.py                    # LakeEnv、lake_env
    money_forward_helpers.py       # FIXTURES、JAN、read、edit、rewrite、drop_line など
    test_money_forward_parse.py    # TestClassifyFile、TestParseFiles
    test_money_forward_pipeline.py # TestRun、TestTableCounts、TestNoDltTelemetry
```

- `money_forward_helpers.py` には、2 つの test file と `conftest.py` に重複している定数 (`FIXTURES`、`JAN`) と、片方の file にしかなくても source 単位で使い回せる helper を置く。どれを移すかは実装で決め、片方でしか使わないものは file に残してよい。
- helper の名前と引数は変えない。test の本体が同じ名前で呼べるようにするためである。
- test file は `from money_forward_helpers import ...` で import する。pytest の既定の import mode (`prepend`) が、`__init__.py` のない test の directory を `sys.path` に足すので import できる。実装の最初に、この import と、本物の `ingestion` package の import が両立することを確かめる。両立しない場合は本人に相談する。
- `TestNoDltTelemetry` は、`tests/conftest.py` の autouse fixture の働きを確かめる class である。今の file (`test_money_forward_pipeline.py`) に残す。

### rename と marker

各 test の名前を次の表のとおりに変え、marker 列の完了基準 (feature は `mf-csv-ingest`) の marker を付ける。
`def` の行は、class の中の字下げと `self` を含めて black の行長に収まる (最長は 92 字)。

実装時に、`self` を数えていなかったため、2 つの名前が当時の行長 (88 字) を超えることが分かった。
本人の判断で、black と flake8 の行長を 120 字に広げ (本人が選択、2026-12-04)、表の名前はそのまま使う。
行長を広げると `ingestion/money_forward.py` も整形し直されるが、AST は変わらない。

| file | class | 旧名 | 新名 | marker |
|---|---|---|---|---|
| parse | `TestClassifyFile` | `test_transactions_file_gives_period_start` | `test_returns_the_period_start_when_given_a_transactions_file` | |
| parse | `TestClassifyFile` | `test_duplicate_download_name_is_rejected` | `test_rejects_a_duplicate_download_name` | |
| parse | `TestClassifyFile` | `test_asset_file` | `test_returns_asset_snapshots_when_given_the_asset_file` | |
| parse | `TestClassifyFile` | `test_period_must_be_one_calendar_month` | `test_rejects_a_period_that_is_not_one_calendar_month` | |
| parse | `TestClassifyFile` | `test_unknown_csv_is_rejected` | `test_rejects_an_unknown_file_name` | |
| parse | `TestParseFiles` | `test_rows_and_types` | `test_returns_rows_with_fixed_names_and_types` | |
| parse | `TestParseFiles` | `test_extra_column_is_rejected` | `test_rejects_a_header_with_an_extra_column` | |
| parse | `TestParseFiles` | `test_renamed_column_is_rejected` | `test_rejects_a_header_with_a_renamed_column` | |
| parse | `TestParseFiles` | `test_bad_values_name_file_and_line` | `test_names_the_file_and_line_when_a_value_is_malformed` | |
| parse | `TestParseFiles` | `test_date_outside_period_is_rejected` | `test_rejects_a_date_outside_the_period` | |
| parse | `TestParseFiles` | `test_two_files_for_the_same_month_are_rejected` | `test_rejects_two_files_for_the_same_month` | |
| parse | `TestParseFiles` | `test_cp932_only_characters_are_decoded` | `test_decodes_characters_that_exist_only_in_cp932` | |
| pipeline | `TestRun` | `test_2_1_loads_rows_with_fixed_names_and_types` | `test_loads_rows_with_fixed_names_and_types` | 2.1 |
| pipeline | `TestRun` | `test_2_2_reloading_the_same_files_changes_nothing` | `test_changes_nothing_when_the_same_files_are_reloaded` | 2.2 |
| pipeline | `TestRun` | `test_2_3_reloading_a_month_propagates_deletes_and_updates` | `test_propagates_deletes_and_updates_when_a_month_is_reloaded` | 2.3 |
| pipeline | `TestRun` | `test_2_3_deletes_propagate_when_rows_are_stored_as_parquet` | `test_propagates_deletes_when_rows_are_stored_as_parquet` | 2.3 |
| pipeline | `TestRun` | `test_2_4_asset_snapshots_keep_daily_rows_and_take_new_values` | `test_keeps_daily_rows_and_takes_new_values_when_assets_are_reloaded` | 2.4 |
| pipeline | `TestRun` | `test_2_5_unexpected_header_fails_without_loading` | `test_fails_without_loading_when_a_header_column_is_missing` | 2.5 |
| pipeline | `TestRun` | `test_2_5_extra_column_fails_without_loading` | `test_fails_without_loading_when_there_is_an_extra_column` | 2.5 |
| pipeline | `TestRun` | `test_2_6_date_outside_the_month_fails_without_loading` | `test_fails_without_loading_when_a_date_is_outside_the_month` | 2.6 |
| pipeline | `TestRun` | `test_2_7_partial_month_file_fails_without_loading` | `test_fails_without_loading_when_a_file_covers_part_of_a_month` | 2.7 |
| pipeline | `TestRun` | `test_2_7_same_month_twice_fails_without_loading` | `test_fails_without_loading_when_a_month_comes_twice` | 2.7 |
| pipeline | `TestRun` | `test_3_plain_duckdb_can_attach_the_lake` | `test_lets_plain_duckdb_attach_the_lake` | 3 |
| pipeline | `TestRun` | `test_lake_files_stay_in_lake_dir` | `test_writes_lake_files_only_under_the_lake_dir` | |
| pipeline | `TestRun` | `test_missing_directory_fails_without_creating_the_lake` | `test_fails_without_creating_the_lake_when_the_directory_is_missing` | |
| pipeline | `TestTableCounts` | `test_counts_report_a_table_without_rows_as_missing` | `test_reports_the_count_as_missing_when_a_table_has_no_rows` | |
| pipeline | `TestNoDltTelemetry` | `test_dlt_telemetry_is_off_in_the_tests` | `test_turns_dlt_telemetry_off` | |

file 列の parse は `tests/ingestion/test_money_forward_parse.py`、pipeline は `tests/ingestion/test_money_forward_pipeline.py` である。
`TestRun` の中は、表の順 (marker の付いた test を完了基準の順に、その後に marker のない test) に並べる。
parse の test は、2.5 から 2.7 の前提になる規則を確かめる補助的な test なので、marker を付けない。

### 旧名の参照

`feature_list.json` の `mf-csv-ingest` の evidence は、test を旧名 (`test_2_1 .. test_2_7`、`test_3_plain_duckdb_can_attach_the_lake`) と旧い path で名指ししている。
名前から番号を外すので、rename 後はどれも名前では見つからない。
今後は `criterion` marker が完了基準と test の対応を表す。
evidence は 2026-12-03 に実行した結果の記録なので、書き換えない (本人が承認、2026-12-04)。
この spec の rename 表を、旧名と新名の対応表とする。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `.claude/rules/pytest.md` があり、上の「rules」を書いている。AGENTS.md の構成表に `.claude/rules/` の行があり、`tests/` の行が新しい構成を表している。
2. test の file、class、名前、marker が、上の「移したあとの構成」と rename 表のとおりである。
   - `uv run --frozen pytest --collect-only -q` で集めた test の数が 31 のままである。
   - `uv run --frozen pytest --collect-only -q -m criterion` で集めた test の数が 11 である。
   - 旧名を `grep` すると `tests/` に 0 件で、`grep -rE 'def test_[0-9]' tests` も 0 件である。
3. test の本体が変わっていない。main の旧い file と新しい file の各 test 関数を rename 表で対応づけ、関数の本体 (`body`) の `ast.dump` が 27 関数すべてで一致する (comment、字下げ、decorator は body に現れない)。比べた script と結果を evidence に書く。
4. 登録していない marker が error になる。`pyproject.toml` に `--strict-markers` と `criterion` の登録があり、未登録の marker を付けた使い捨ての test を scratchpad で実行すると collection が失敗する。
5. 同じ定数や helper の定義が、`tests/` の複数の file にない。
6. すべての test 関数に `# Then` か `# When / Then` の comment がある (27 関数)。
7. `bash init.sh` が exit 0 で終わる (pytest 31 passed)。
8. 新しい session の `/memory` に `.claude/rules/pytest.md` が出る (人間が確認)。
