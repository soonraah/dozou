# claude-progress.md

agent が session ごとに作業を記録するログである。
新しい session は、最初に最新の entry を読んで前回の続きから始める。
entry は session の終わりに、新しいものを下に追記する。
見出しは日付と branch 名にする。連番にすると、並行する worktree の間で番号が衝突するためである。

Verification には、その session で実際に実行した検証の command と結果を書く。
Commits には、その session で作った commit の短い hash を書き、起動時に `git log` と突き合わせられるようにする。

Interventions は、日曜の振り返りで人間の介入の回数と種類を数えるために使う。
人間が会話で修正や判断を指示した場合も、agent が session の終わりに記録する。
種類は `permission` (許可の確認で止まった)、`decision` (判断を人間に求めた)、`rework` (品質不足でやり直した)、`by-design` (実データでの実行や新しい session での確認など、設計上人間だけが行う確認) のいずれかにする。
`by-design` は記録するが、戦略テストの終了条件の介入の数には含めない。
PR の後に review の指摘の修正を頼まれた場合も、`rework` として記録する。
介入が無かった場合は `- none` と書く。

## Entry の書式

```markdown
### YYYY-MM-DD — <branch 名>

- Feature: <feature_list.json の id>
- Goal: <この session で目指したこと>
- What was done: <やったこと>
- Verification: <実行した検証の command と結果>
- Commits: <短い hash の一覧>
- Decisions: <決めたことと理由>
- Issues: <残った問題、リスク、ブロッカー>
- Next: <次の session で最初にやること>
- Interventions:
  - <permission | decision | rework>: <内容>
```

## Sessions

### 2026-11-28 — feat/agent-data-tooling

- Feature: agent-data-tooling
- Goal: dlt の pipeline を agent が実装できるよう、dlt 向けの MCP server、docs の入口、DuckDB の skill を Claude Code から使えるようにする。
- What was done:
  - deep-research で dlt 向けの Claude Code tooling を調べた。
  - dltHub AI Harness を scratchpad で試したうえで、license を理由に見送った。
  - dlt-mcp を dev 依存と `.mcp.json` に入れた。`search_docs` のため `lancedb<0.26` と `chonkie==1.4.2` を固定した。
  - `.dlt/config.toml` で telemetry を止め、`.gitignore` に `.dlt/secrets.toml` を足した。
  - AGENTS.md の構成の表と、dlt の docs の引き方を更新した。
  - 完了基準 3 と 4 は、新しい session (verify-tooling) で確かめた。
- Verification:
  - `bash init.sh` → exit 0
  - `uv tree --frozen | grep -c dlthub` → 0
  - 新しい session で `/mcp` の `dlt` が connected (人間が確認)。`list_pipelines` と `search_docs("read_csv encoding")` が成功した。
  - 新しい session で duckdb-skills の skill 9 個が読み込まれた。Shift_JIS の sample CSV を `read_csv(..., encoding='shift_jis')` で読み、3 列 3 行が返った。
  - `python3 -m json.tool` で `.mcp.json` と `feature_list.json` が通った。
- Commits: 4080fbb, 437fe8c, e917419, および本 entry を含む commit
- Decisions:
  - AI Harness を見送り、dlt-mcp、`llms.txt`、duckdb-skills にした。AI Source Available License は dltHub Services の外での利用を認めず、EULA の本文は 404 だった (本人が選択)。
  - dlt の telemetry を止めた。
  - DuckDB の CLI は brew で入れた。
- Issues:
  - `search_docs` の index は dlt 1.18.1 のもので、repo の 1.32.0 より古い。
  - dlt-mcp は 2026-02 から release がない。
  - duckdb-skills の `read-file` は、既定のままでは Shift_JIS の CSV を読めない。`encoding='shift_jis'` の指定が要る。
  - `~/.dlt/pipelines/` に、以前の repo の `money_forward` pipeline がある。
- Next: `mf-csv-ingest` の spec を書く。encoding と pipeline 名 (既存の `money_forward` と衝突しないもの) を決める。
- Interventions:
  - decision: `init.sh` の再実行、deep-research の実施、duckdb-skills の採用、feature の追加を指示した。
  - decision: EULA の本文の捜索を指示した。
  - rework: 最初の spec (AI Harness 構成) を、dlt-mcp 構成に書き直した。
  - decision: 書き直した spec を承認した。
  - permission: `.claude/settings.json` に `enabledMcpjsonServers` を追加した (sandbox で保護された file のため)。
  - permission: duckdb-skills を claude.ai から導入した。
  - permission: `brew install duckdb` を実行した。
  - permission: 新しい session で `/mcp` の接続を目視で確認した。

### 2026-12-03 — feat/mf-csv-ingest

- Feature: mf-csv-ingest
- Goal: MoneyForward の CSV 2 種類 (家計簿、資産推移) を dlt で local の DuckLake の bronze に取り込む。
- What was done:
  - spec を壁打ちして書き、承認を得た。plan を書いた。
  - dlt を `dlt[ducklake]` に切り替え、merge (`delete-insert`) の挙動を scratchpad の spike で確かめた。
  - `ingestion/money_forward.py` に、CSV の検証と変換、dlt の source、DuckLake (sqlite catalog) への load、実行用の `main` を実装した。
  - 架空の値の fixture (cp932) と pytest 30 件を書いた。
  - README に本人向けの実行手順を、AGENTS.md の構成表に `ingestion/` と `tests/` を書いた。
  - 本人が実データで実行し、行数が CSV と一致することを確かめた。その過程で見つかった不備 (存在しない directory で成功してしまう、table がないと行数表示で落ちる) を直した。
- Verification:
  - `bash init.sh` → exit 0 (pytest 31 passed)
  - `uv tree --frozen | grep -ci pandas` → 0
  - 本人の実行: `uv run python ingestion/money_forward.py` → transactions 263 rows、asset_snapshots 170 rows。`wc -l` からヘッダーを引いた行数も 263 と 170 で一致した。
- Commits: f6a8049, b0faff6, 9696c2d, d443e4a, da8ae34, 717061b, 97aa604, a757f3d, d2de4ca, 565e9c3 (本 entry)、および test 中の telemetry を止める commit
- Decisions:
  - bronze で止め、dataset は source ごとに `brz_money_forward` とした。table は `transactions` と `asset_snapshots`。
  - 家計簿は pk `id`、merge_key `source_month` で月ごとに入れ替え、MoneyForward で消えた明細を bronze からも消す。資産推移は pk `date` の merge で、MoneyForward が落とした日次の行を残す。
  - 列は位置ではなくヘッダー名で対応づけ、型を固定した。以前の repo の位置による対応は、資産推移の列が 9 列に増えたため使えない。
  - `_loaded_at` 列は作らず、`_dlt_load_id` と `_dlt_loads` で代える。
  - DuckLake の credentials は object で渡す。dict だと `storage` が黙って無視され、作業 directory に data が書かれた。regression test で防いでいる。
  - DuckLake は 10 行以下の insert を Parquet にせず catalog に入れる。Parquet の経路でも削除が伝わる test を足した。
  - file 名の NFC 正規化は入れなかった。file 名に NFD で分解される文字がないため。
  - directory は `pipelines/` ではなく `ingestion/` にした。dbt も pipeline なので区別がつかず、`dlt/` は pytest の下で `dlt` package を隠すため。
  - 読み先に CSV が 1 つもない場合は失敗させる。`filesystem` source は存在しない directory を空として扱うため。
  - test 中も dlt の telemetry を止める。test は空の作業 directory で動くため repo の `.dlt/config.toml` が読まれず、telemetry が既定 (有効) になっていた。`conftest.py` の autouse fixture で `RUNTIME__DLTHUB_TELEMETRY=false` を設定した。
- Issues:
  - ヘッダー行だけの月の file では、その月の行が消えない (その月の `source_month` を持つ行がなく、merge_key による削除が走らない)。めったに起きない。
  - pytest が一度だけ 5 分以上止まった (Parquet の test を足した直後)。その後は再現せず、原因は不明。
  - MoneyForward の support page は 403 で読めなかった。
  - dlt-mcp の `search_docs` の index は 1.18.1 で、DuckLake の細部は llms.txt と source で確かめた。
  - 実データの load は 1 か月分 (2026-10) だけで確かめた。
- Next: S3 + GitHub Actions からの取り込み、または dbt project の追加の spec を書く。
- Interventions:
  - decision: 範囲を bronze までにした。
  - decision: test は repo の架空の fixture で行い、実データは将来 S3 + GitHub Actions から読む方針にした (まずは local から)。
  - decision: 対象の CSV 2 種類、PK、cp932、列の英語 snake_case への対応づけを指示した。
  - decision: pipeline、dataset、table、DuckDB の database の名前 (`dozou`) を決めた。
  - decision: `.gitignore` の entry は `/tmp/` ではなく `tmp/` だと指摘した。
  - decision: DuckLake の sqlite catalog を採用し、置き場所を repo の外 (`~/.local/share/dozou/`) にした。
  - decision: MoneyForward で消えた明細は bronze からも消し、資産推移の日次の行は残す (merge) と決めた。
  - decision: spec を承認し、plan と実装の開始を指示した。
  - decision: top-level の directory 名の変更を提起し、`ingestion/` を採用した。
  - permission: 完了基準 4 として、実データでの load と行数の確認を本人が行った。
  - rework: 本人が fixture で本番の lake に load したため、`~/.local/share/dozou` と `~/.dlt/pipelines/dozou_money_forward` を本人が消した。
  - rework: 実データの実行で path を打ち間違えた際に、pipeline が失敗しない不備が見つかり、修正した。
  - decision: test case の独立性を質問した。確かめる過程で test 中の telemetry が有効だと分かり、止める修正を指示した。

### 2026-12-04 — chore/test-naming-rules

- Feature: pytest-rules
- Goal: pytest の rules を `.claude/rules/` に置き、既存の test 31 件をその rules に合わせる。
- What was done:
  - `.claude/rules/` が AGENTS.md だけの構成でも読み込まれることを、公式の docs (memory) で確かめた。
  - 本人と壁打ちして spec を書き、承認を得た。plan を書いた。
  - test を `tests/ingestion/` に移し、`lake_env` を `tests/ingestion/conftest.py`、重複した定数と helper を `tests/ingestion/money_forward_helpers.py` にまとめた。
  - pipeline の test を `TestRun`、`TestTableCounts`、`TestNoDltTelemetry` に入れ、27 関数を rename し、完了基準の test 11 件に `criterion` marker を付け、全 test に Given/When/Then の comment を足した。変換は ast で test の source を切り出す script で行った。
  - `pyproject.toml` に `--strict-markers` と `criterion` marker を登録した。
  - `.claude/rules/pytest.md` を書き、AGENTS.md の構成表に `.claude/rules/` と新しい `tests/` を書いた。
  - black と flake8 の行長を 88 字から 120 字に広げ、`ingestion/money_forward.py` と test を整形し直した。black が 1 行に並べた暗黙の f-string の連結 2 か所は、1 つの f-string にまとめた (AST は同じ)。
- Verification:
  - `bash init.sh` → exit 0 (pytest 31 passed)
  - `uv run --frozen pytest --collect-only -q` → 31 tests、`-m criterion` → 11/31
  - 旧名の grep → 0 件、`grep -rE 'def test_[0-9]' tests` → 0 件、class と marker の ast による照合 → 不一致 0
  - plan の Task 4 の script (本体の `ast.dump` の比較) → 27/27 一致
  - 綴りを誤った marker の test → collection error (`'critreion' not found in markers`)
  - 重複した定義 → 0、`# Then` か `# When / Then` のある test → 27/27
  - 行長を 120 字にした後に上を再実行し、同じ結果。整形の前後で `ingestion/money_forward.py` の `ast.dump` が一致
- Commits: 2654dc2、2641d11、3b1d309、d738c21、fcb257b、321354b、および `pass` にする commit
- Decisions:
  - 命名は `test_<BEHAVIOR>[_when_<CONDITION>]`。`it_should` は付けない。
  - 完了基準の番号は名前に入れず、`criterion("<feature id>", "<番号>")` marker で表す。番号は spec ごとにしか意味がなく、test と完了基準は多対多で、振る舞いが変わるたびに名前と evidence の参照が切れるため。
  - rules の file 名は `pytest.md`、feature id は `pytest-rules` にした。最初は `unit-tests.md` / `unit-test-rules` だったが、後で追加する dbt の unit test は書き方が異なるため、tool の名前で区別する。
  - rules は `paths` の frontmatter を付けず常に読み込む。path-scoped だと新しい test file の最初の Write で読まれず、frontmatter が pymarkdown に引っかかるため。
  - mf-csv-ingest の evidence は旧名のまま書き換えない。spec の rename 表を対応表にする。
  - test の directory に `__init__.py` を置かない。共通の helper は `from money_forward_helpers import ...` で import する (pytest の `prepend` import mode)。
  - spec の行長の見積もりで `self` を数えておらず、2 つの名前が 88 字を超えた。一度は名前を短くしたが、本人の判断で行長を 120 字に広げ、承認された名前に戻した。rules には行長の数字を書かず、`pyproject.toml` の設定を指す。
- Issues:
  - 完了基準 8 (新しい session の `/memory` に rules が出る) は、本人が確認した。`status` を `pass` にした。
  - spec の編集 script の置換で、「## 完了基準」が「### 完了基準との対応」に先に一致し、後半が一度消えた。書き直して lint を通した。
- Next: 完了基準と `criterion` marker の対応を自動で検査する仕組みを検討する。または、S3 + GitHub Actions からの取り込みか dbt project の spec を書く。
- Interventions:
  - decision: 規約を AGENTS.md ではなく rules に置くと決めた (起点の session)。
  - decision: 命名を `test_<BEHAVIOR>[_when_<CONDITION>]` に、作業を feature として扱うと決めた。
  - rework: 範囲を命名から unit test 全般に広げ、さらに構造化 (file の配置、class、共通化、並べ方) を足した。
  - decision: Given/When/Then の comment、assert は複数可、mock しない、速い test と遅い test を分けない、と決めた。
  - decision: source の階層を写す、常に class でまとめる、helper を今回共通化する、と決めた。
  - rework: 完了基準の番号を名前に入れることの得失を質問し、marker 方式に spec を直させた。
  - decision: spec を承認した。
  - decision: 承認後に名前を短くしたことについて 88 字の根拠を質問し、black と flake8 の行長を 120 字に広げることと、この PR に入れることを決めた (範囲の外の `ingestion/money_forward.py` の整形を含む)。
  - decision: rules の file 名を pytest のものと分かる `pytest.md` にし、feature id と spec、plan の名前も `pytest-rules` にそろえると決めた (dbt の unit test と区別するため)。
  - decision: 実装時に rules へ足した「区切りの comment の前には空行を入れる」を承認し、spec に足した。
  - permission: 完了基準 8 として、新しい session の `/memory` に `.claude/rules/pytest.md` が出ることを本人が確認した。

### 2026-12-04 — docs/data-modeling-policy

- Feature: none (docs のみ。本人の判断で feature_list には載せない)
- Goal: MoneyForward を dbt でモデリングする前に、データモデリングの方針を文書にする。
- What was done:
  - 03-refinement と mf-csv-ingest の spec を読み、方針の論点を本人に質問した。
  - `docs/references/data-modeling.md` を書いた (4 層の責務、schema の prefix、層をまたぐ参照、bronze で許す変換、silver と gold の model 名、materialization と test の既定、未確定のこと)。
  - AGENTS.md の構成表に `docs/references/` を足した。
- Verification:
  - `bash init.sh` → exit 0
  - `uv run --frozen pymarkdown scan docs/references/data-modeling.md AGENTS.md claude-progress.md` → 指摘なし
- Commits: (この entry と同じ commit)
- Decisions:
  - bronze は「意味を変えない」変換 (列名、型、空文字の NULL 化、出所の列) を許す。mf-csv-ingest の実装と整合させるため。
  - 振替の除外と資産推移の月末への絞り込みは、mf-csv-ingest の spec の「silver で行う」から gold の fact に移し、silver は判断用の列を残す。分析の目的で変わる行の選別を silver に入れないため。agent の提案で、PR で本人が確認する。
  - MoneyForward の domain 名を `finance` にした (agent の提案)。
  - silver と gold の dbt の model 名は `<domain>__<table 名>` とし、`generate_alias_name` の上書きで `<domain>__` を落とした名前を table 名にする。silver の table 名は source ではなく entity の名前、gold は `dim_<entity>` と `fct_<出来事>`。2 つ目の source は同じ model の中で統合し、gold の参照を付け替えずに済ませるため。
  - silver は view、gold は table を既定にした。
  - silver 以降も bronze と同じ DuckLake (`dozou`) に置く。dbt-duckdb が DuckLake に書けるかは dbt project の feature の最初に確かめる。
  - 文書のステータスは承認の有無ではなく「暫定 (戦略テストの期間)」か「確定」で示し、最終更新日の行を足す。PR で承認してから `main` に入れるので、`main` に「ドラフト」を残さないため。
  - bronze では、元データが期待した形でなければ run 全体を失敗させてよい、と明記した。行だけを捨てることは許さない。既存の pipeline の検証 (ヘッダー、期間、同じ月の file) が文書の範囲に入るようにするため。
  - dbt project の directory は `transformation/` にした。`ingestion/` と同じく役割で名付け、dbt の中の `models/` と紛れないため。
  - platinum layer (`plt_<domain>`、`plt_common`) を足し、gold は dim と fact だけ、wide table と集計は platinum に置く。可視化は gold か platinum を読む。platinum の table は join が負担になったときに初めて作る。
- Issues:
  - dbt-duckdb が DuckLake に model を書けるかは未確認。dbt project の feature の最初に確かめる。
- Next: dbt project の spec を書く (DuckLake への書き込みの spike を含む)。
- Interventions:
  - decision: bronze の変換は「意味を変えない」範囲で許すと決めた。
  - decision: silver を domain ごとにすると決めた。
  - decision: dim / fact を採用し、silver と gold のどちらに置くかの検討を求め、gold に置くと決めた。gold は domain ごと + `gld_common` と決めた。
  - decision: 置き場所を `docs/references/` の新設とした。
  - decision: platinum layer の追加を提起し、gold は dim / fact、platinum は wide table とすると決めた。
  - decision: silver 以降を bronze と同じ DuckLake に置くと決めた。
  - decision: dbt project の directory 名を一緒に検討するよう求め、`transformation/` に決めた。
  - rework: merge すると「ドラフト」のまま `main` に入ることを指摘し、ステータスの運用を決めさせた。
  - decision: 既存の pipeline が方針に違反しないかの確認を求め、検証で失敗させる規則の追記を決めた。
  - rework: silver の model 名を `<source>__<entity>` から `<domain>__<entity>` に直させた。
  - decision: domain の二重は alias で落とすこと、gold も同じ規則 (`<domain>__dim_` / `<domain>__fct_`) にすることを決めた。

### 2026-12-05 — docs/data-pipeline-idempotency

- Feature: none (docs のみ)
- Goal: dlt と dbt の処理を冪等に実行できることを、方針として文書にする。
- What was done:
  - `docs/references/data-pipeline.md` を書いた (冪等性の定義、結果が同じとみなす範囲、冪等性と再現性の違い、dlt と dbt での実現方法、spec の完了基準での確かめ方、未確定のこと)。
  - `docs/references/data-modeling.md` に、冪等性のための model の制約 (実行ごとに変わる値を出力しない、surrogate key は内容から決める) を足し、data-pipeline.md を参照した。
  - AGENTS.md の構成表の `docs/references/` の説明に data-pipeline.md を足した。
- Verification:
  - `bash init.sh` → exit 0
  - `uv run --frozen pymarkdown scan docs/references/ AGENTS.md claude-progress.md` → 指摘なし
- Commits: (この entry と同じ commit)
- Decisions:
  - 冪等性は data-modeling.md ではなく、パイプラインの実行を扱う data-pipeline.md に書く。dlt、dbt、今後の定期実行にまたがる性質で、データの形の規則ではないため。data-modeling.md には model 側の制約だけを置く。
  - dlt では `append` を使わず、`merge` か `replace` にする。
  - 検証は load の前に済ませ、失敗した run が bronze を変えないようにする。
  - gold の surrogate key は、silver でそろえた domain の key の hash にする (SCD type 2 では有効開始日を含める)。gold 以降を毎回作り直すので、business key からの独立 (source の key の変化への強さ) は surrogate key の決め方によらず silver で吸収する。連番とランダムな UUID は、run をまたいで値が変わるので採らない。
  - 冪等性と、最新の入力だけからの再現性を分けて書いた。資産推移の bronze は export の履歴に依存し、作り直せないので backup の対象にする。
- Issues:
  - dlt の ducklake destination と dbt-duckdb で、途中で失敗したときに table が中途半端に残るかは未確認。文書の「未確定のこと」に入れた。
- Next: dbt project の spec を書く (DuckLake への書き込みの spike を含む)。
- Interventions:
  - decision: 冪等性を文書にすることを提起し、data-modeling.md に書くのが適切かの検討を求めた。
  - decision: 別の文書 (data-pipeline.md) に書き、#9 の merge 後に別 PR にすると決めた。
  - rework: business key に依存しない surrogate key との両立を質問し、連番を避ける理由の記述が不正確だと分かった。
  - decision: ランダムな UUID の案を出し、検討の結果、hash を採用すると決めた。

### 2026-12-05 — docs/naming-rules

- Feature: none (docs のみ)
- Goal: table と column の命名の規則を文書にする。
- What was done:
  - `docs/references/naming.md` を書いた (共通の規則、schema の命名、model 名と table 名、column の命名、未確定のこと)。
  - `docs/references/data-modeling.md` の命名の節 (schema の命名、model 名と table 名、silver / gold / platinum の model 名) を naming.md に移し、data-modeling.md からは naming.md を参照するようにした。
  - AGENTS.md の構成表の `docs/references/` の説明に naming.md を足した。
- Verification:
  - `bash init.sh` → exit 0
  - `uv run --frozen pre-commit run --files docs/references/naming.md docs/references/data-modeling.md AGENTS.md claude-progress.md` → pymarkdown Passed
- Commits: (この entry と同じ commit)
- Decisions:
  - 命名の規則は `.claude/rules/` ではなく `docs/references/naming.md` に置く。人間も dbt の model を書くときに従う規則であり、data-modeling.md にある table の命名と 2 か所に分かれるのを避けるため。
  - silver の domain の key は `<entity>_id`、gold の surrogate key は `<entity>_key` とし、fact の外部 key は dim の key と同じ名前にする。
  - silver 以降の日付は `<出来事>_date`、日時は `<出来事>_at` とし、予約語の `date` だけの名前を使わない。
  - bronze の column 名は ingestion の spec の対応に従い、silver 以降の規則で変えない。
  - 既存の慣習 (`_` で始まる管理の列、silver と fct は複数形、dim は単数形) を規則として書いた。
  - 真偽値の prefix は `is_`、`has_`、`can_`、`should_` を許す。
  - 集計の column は `num_`、`sum_`、`avg_`、`min_`、`max_` の prefix で集計の種類を示し、元の column の単位の suffix を残す。
  - 量の column は単位を suffix で付ける。通貨は ISO 4217 の code の小文字 (`_jpy`、`_usd`) とし、bronze の `_yen` は silver で `_jpy` に変える。時間と距離は略した表記に固定する (`_ms`、`_sec`、`_min`、`_hour`、`_day`、`_m`、`_km`)。複数の通貨が入る column は、`amount` と ISO 4217 の `currency_code` に分ける。
  - 金額の符号は entity によって意味が違うので、column 名ではなく column の description に書く。
- Issues:
  - 挙げていない単位、集計と単位以外の略語、lint は「未確定のこと」に残した。
- Next: dbt project の spec を書く (DuckLake への書き込みの spike を含む)。
- Interventions:
  - decision: 命名の規則の置き場所を相談し、`docs/references/` に新設すると決めた。
  - decision: key の column を `<entity>_id` / `<entity>_key` にすると決めた。
  - decision: 日付と日時の column を `<出来事>_date` / `_at` にすると決めた。
  - rework: 真偽値の prefix に `has_` などを許すこと、集計の prefix と通貨以外の単位の suffix を決めること、複数の通貨を扱う table では通貨を別の column に持つことを指示した。
  - decision: 通貨の suffix を ISO 4217 の code にし、金額の符号は entity 次第とすると決めた。
  - decision: bronze の `_yen` の column 名は変えず、silver で `_jpy` に変えると決めた。
  - rework: 単位を略さない規則では column 名が長くなるので、`_sec` などの略した表記にするよう指示した。

### 2026-12-05 — chore/dbt-agent-skills

- Feature: none (Claude Code の設定のみ)
- Goal: dbt の agent skills (dbt-labs/dbt-agent-skills) を project に追加する。
- What was done:
  - `.claude/settings.json` に、`extraKnownMarketplaces` で marketplace の `dbt-agent-marketplace` (GitHub の `dbt-labs/dbt-agent-skills`) を、`enabledPlugins` で `dbt@dbt-agent-marketplace` を宣言した。
  - AGENTS.md の構成表の `.claude/settings.json` の説明に plugin を足した。
- Verification:
  - `bash init.sh` → exit 0
  - `git commit` の pre-commit → pymarkdown、conventional-pre-commit Passed
- Commits: a1d74ca、この entry の commit
- Decisions:
  - skill の file を repository にコピーせず、project の設定で plugin を宣言する。更新を plugin の仕組みに任せ、vendoring した file の管理を避けるため。
  - 入れる plugin は `dbt` だけにする。`dbt-migration` は移行するときに一度だけ使うもので、`dbt-extras` は補助的な skill なので入れない。
- Issues:
  - plugin の install と skill の読み込みは、session を開き直して承認するまで確かめていない。
  - dbt project (`dbt_project.yml`) がまだないので、多くの skill はその作成後に効く。
- Next: dbt project の spec を書く (DuckLake への書き込みの spike を含む)。
- Interventions:
  - decision: dbt-labs/dbt-agent-skills を project に追加するよう指示した。
  - decision: push して PR を作成すると決めた。

### 2026-12-05 — chore/superpowers-plugin

- Feature: none (Claude Code の設定のみ)
- Goal: AGENTS.md が前提にしている superpowers の plugin を、project で有効にする。
- What was done:
  - superpowers は 2026-11-23 に project scope で install されていた (`~/.claude/plugins/installed_plugins.json`) が、`.claude/settings.json` の `enabledPlugins` になく、session で skill が読み込まれていなかった。`git log -S superpowers` で、settings.json の履歴に一度も入っていないことを確かめた。
  - `.claude/settings.json` の `enabledPlugins` に `superpowers@claude-plugins-official` を足した。公式の marketplace なので `extraKnownMarketplaces` は足していない。
  - AGENTS.md の構成表の `.claude/settings.json` の説明に plugin を足した。
- Verification:
  - `bash init.sh` → exit 0 (pytest 31 passed)
  - `python3 -m json.tool .claude/settings.json` → 通った
  - `git commit` の pre-commit → Passed
- Commits: この entry と同じ commit
- Decisions:
  - user scope ではなく project の設定で有効にする。AGENTS.md が superpowers の flow を前提にしており、repository を clone した環境で同じ skill が読み込まれるようにするため。
- Issues:
  - skill の読み込みは、新しい session を開くまで確かめていない。
- Next: 新しい session で superpowers の skill が読み込まれることを確かめ、dbt project の spec を書く (DuckLake への書き込みの spike を含む)。
- Interventions:
  - decision: superpowers が project にあるはずだと指摘し、有効にする PR の作成を指示した。

### 2026-12-05 — feat/dbt-project

- Feature: dbt-project
- Goal: `transformation/` に dbt project を置き、sample の model で dbt-duckdb が DuckLake に書き込めることを確かめる。
- What was done:
  - spec (`docs/superpowers/specs/2026-12-05-dbt-project-design.md`) と plan (`docs/superpowers/plans/2026-12-05-dbt-project.md`) を書いた。spec の前に、scratchpad で dbt から DuckLake への view と table の書き込み、2 回目の build、dlt が作った lake への build を確かめた。
  - `dbt init dozou --skip-profile-setup` で骨組みを作り、`transformation/` に移した。`profiles.yml` は `:memory:` の DuckDB に DuckLake を `dozou` として attach し、lake は `DOZOU_LAKE_DIR` (未設定なら `~/.local/share/dozou`) で選ぶ。
  - `generate_schema_name` と `generate_alias_name` を上書きし、`models/<層>/<domain>/<domain>__<table>.sql` を `<prefix>_<domain>.<table>` に書く。規則から外れた model は parse で失敗させる。
  - sample の model (`slv_sample.examples` の view、`gld_sample.fct_examples` の table、100 行) を置いた。
  - `tests/transformation/` に、`dbtRunner` で dbt を呼び、`tmp_path` の lake を素の DuckDB で確かめる test を置いた。
  - AGENTS.md の構成表と README.md を更新した。
- Verification:
  - `bash init.sh` → exit 0 (pytest 46 passed)
  - `uv run --frozen pytest tests/transformation -m criterion` → 11 passed
  - 実データの lake での `dbt debug` → `All checks passed!` (人間)
  - branch 全体の review (fresh reviewer) → Critical なし、Important 3 件を修正
- Commits: f63ac35、cbee38b、dbc0bea、9120c3f、cdcf857、47eacd9、8382c92、813f12f、この entry の commit
- Decisions:
  - lake は `DOZOU_LAKE_DIR` だけで選ぶ。dbt の `--vars` と target の分割は、ingestion と指定方法が食い違うので採らない。
  - schema は model の path から macro で決める。directory ごとの `+schema` は書き忘れた model が規則から外れるため。`config(schema/alias)` も違反として扱う。
  - 実データの lake では今は `dbt debug` だけを行う。sample の schema を残さないため。
  - dbt-duckdb は DuckDB を class 変数に持ち、同じ process の `dbtRunner` の呼び出しで使い回す。test では呼び出しごとに閉じ、新しい process と同じ経路にする。
  - dbt の生成物の置き場は、`dbt debug` が `--target-path` を受け付けないので、test では `DBT_TARGET_PATH` と `DBT_LOG_PATH` で指定する。
- Issues:
  - review の Minor を残した: `DOZOU_LAKE_DIR=""` のとき dbt は失敗するが ingestion は実データの lake を使う。`models/<層>/<domain>/` より深い model と versioned model は名前の規則から漏れる。seed と snapshot は `dozou.main` に書かれる。
  - dbt-duckdb が DuckLake の table を作り直す途中で失敗したときの状態は、確かめていない。
- Next: 最初の本番の model (MoneyForward の silver) の spec を書く。その feature で sample の model を消し、bronze の `sources:` を定義する。
- Interventions:
  - decision: dbt project を追加し、具体的な model は作らず sample で十分、`dbt debug` を成功させるよう指示した。
  - decision: DuckLake への書き込みを sample の model の build で確かめる案 (A) を選んだ。
  - decision: lake の切り替えに dbt の vars を使えるかを尋ね、env var だけにすると決めた。
  - decision: 骨組みを `dbt init` で作るよう指示した。
  - decision: spec を承認し、Native の実行を選んだ。
  - decision: 実データの lake で `dbt debug` を実行し、成功を確かめた (完了基準 3)。

### 2026-12-05 — feat/dbt-unit-tests

- Feature: dbt-unit-tests
- Goal: sample の gold model に dbt の unit test を置いて置き方の型を決め、`init.sh` で実行する。
- What was done:
  - dbt docs (v1.12) で unit test の置き場と前提を調べ、scratchpad の spike で、親の model が lake にないと失敗し、`dbt run --empty` の後なら通ることを確かめた。
  - spec (`docs/superpowers/specs/2026-12-05-dbt-unit-tests-design.md`) と plan (`docs/superpowers/plans/2026-12-05-dbt-unit-tests.md`) を書いた。
  - `transformation/models/gold/sample/_sample__unit_tests.yml` に unit test `sample__fct_examples__keeps_every_example` を置いた。
  - `init.sh` に step 6 を足した。`tmp/` の下に `mktemp -d` で lake を作り、`dbt run --empty` の後に `dbt test --select test_type:unit` を実行し、`trap` で lake を消す。
  - `dbt build` が unit test も実行するので、`test_dbt_project_build.py` の build の node の種類に `unit_test` を足した。
  - README.md の dbt の節に、unit test の置き方と、subshell で実行する command を書いた。
- Verification:
  - `bash init.sh` → exit 0 (pytest 46 passed、step 6 で unit test PASS=1)
  - 期待値を壊すと step 6 は exit 1 (`FAIL 1`)。成功時と失敗時のどちらでも `tmp/` に lake は残らない。
  - branch 全体の review (fresh reviewer) → Critical なし。Important 1 件 (記録の未更新) を対応し、README の command の Minor を Important に上げて修正した。
- Commits: 1c964ea、9e4ec8a、6e57925、cf310e6、この entry の commit
- Decisions:
  - unit test は directory ごとの `_<domain>__unit_tests.yml` に置き、名前は `<model>__<振る舞い>` にする。入力と期待値は inline の dict で、要る列だけを書く。
  - silver の sample は `ref` がなく `range()` だけなので、unit test の対象にしない。
  - README の command は subshell にする。`DOZOU_LAKE_DIR` が手元の shell に残ると、後で実データの lake に向けたつもりの command が tmp の lake を見るため。また、一部だけを貼ったときに実データの lake に書き込むおそれを減らすため。
- Issues:
  - sample の model と unit test を消すと、step 6 は unit test 0 件のまま exit 0 で通る。
  - model が bronze の `source()` を読むようになると、使い捨ての lake に bronze の table がないので step 6 は失敗する。最初の本番の model の feature で、lake に bronze を用意する必要がある。
  - 実データの lake で `dbt build` するときに unit test を除外する設定は、まだない。
- Next: 最初の本番の model (MoneyForward の silver) の spec を書く。上の Issues の 3 点を含める。
- Interventions:
  - decision: sample の dbt model に unit test を追加し、置き方を調べて提案し、`init.sh` で実行するよう指示した。
  - decision: model を変えずに今の gold の model で unit test を書くと決めた。
  - decision: unit test を directory ごとの専用 file に置く案 (A) を選んだ。
  - decision: spec を承認し、Native の実行を選んだ。
  - decision: 既存の pytest の build の期待値に `unit_test` を足すと決めた (test の変更の承認)。

### 2026-12-05 — feat/mf-silver

- Feature: mf-silver
- Goal: `brz_money_forward` の 2 つの table を、dbt で `slv_finance` の view (`transactions`、`asset_snapshots`) にする。
- What was done:
  - spec (`docs/superpowers/specs/2026-12-05-mf-silver-design.md`) と plan (`docs/superpowers/plans/2026-12-05-mf-silver.md`) を書いた。
  - `models/bronze/money_forward/_money_forward__sources.yml` に bronze の source を定義し、`models/silver/finance/` に 2 つの model、data test、unit test を置いた。
  - `asset_snapshots` に `is_latest_in_month` (同じ暦の月で `snapshot_date` が最大の行) を足した。
  - test の helper (`load_bronze`、`connect_lake`、`columns`、`bronze_rows`) を `tests/transformation/dbt_helpers.py` にまとめ、既存の build の test が bronze を取り込んでから build するようにした。
  - `init.sh` の step 6 で、使い捨ての lake に fixture の bronze を取り込んでから unit test を実行するようにした。
  - README.md の dbt の節に、実データの lake で silver を build する command を書いた。
- Verification:
  - `bash init.sh` → exit 0 (pytest 53 passed、step 6 で unit test PASS=2)
  - 期待値を壊すと step 6 は exit 1 (`FAIL 1`)。lake は残らない。
  - 実データの lake で `dbt build --select silver.finance` → PASS=7、行数は bronze と silver で transactions 263 = 263、asset_snapshots 170 = 170 (人間)
  - branch 全体の review (fresh reviewer) → Critical なし。Important 2 件 (年をまたぐ同じ月の test の欠落を修正、spec の例の修正の承認)。Minor 4 件のうち 2 件を、人間の指示で修正した。
- Commits: c333666、584c7c9、c9817c7、1f04758、1f2dd3b、5b01f0c、a74f8e0、82d4f7e、5f421c2、この entry の更新の commit
- Decisions:
  - test の lake の bronze は、fixture の CSV を ingestion の `run()` で取り込んで作る。bronze の列の定義を 1 か所に保つため。
  - `asset_snapshots` は wide の形のままにし、`total_yen` は `total_jpy` にする (同じ行の内訳の和なので `sum_` を付けない)。`source_month` は silver に持ち込まない。
  - sample の model は消さない。gold の table の parquet の test と sample の unit test の代わりになる model がまだないため。最初の本番の gold の feature で消す。
  - 実データの lake では `--select silver.finance` で build し、unit test は除外しない。
  - dbt の YAML の `description` (source、model、column、unit test) は日本語で書き、technical term は英語にする。規則は `docs/references/data-modeling.md` の「description の言語」に書いた。YAML と SQL の comment は対象にしない (agent の判断)。
  - dbt-project の 2.2 の test は、dbt が作る schema (`brz_` 以外) だけを確かめる。dlt の merge が作る `brz_money_forward_staging` に依存しないため。bronze の schema は 2.5 と mf-silver 2.4 で確かめる。
- Issues:
  - review の Minor を 2 件残した: step 6 は repo の root で dlt を実行するので `.dlt/secrets.toml` を読む。取り込みの `python -c` が init.sh と README に重複する。対策案 (`tests/transformation/load_fixture_bronze.py` に取り込みをまとめ、`DLT_PROJECT_DIR` で `.dlt/` から切り離す) は別の feature で行う。
  - `dbt_project.yml` の `models.dozou.platinum` は対象の model がなく、dbt が warning を出す (前の feature から)。
- Next: MoneyForward の gold (`dim_*`、`fct_*`) の spec を書く。その feature で sample の model と unit test を消し、dbt-project 2.3 の test を本番の gold の table に付け替える。
- Interventions:
  - decision: dbt で silver layer に MoneyForward の model を追加するよう指示した。
  - decision: 資産推移の「月末の行」を、その月の最新の行とする案 (B) を選んだ。
  - decision: test の lake の bronze を、fixture を取り込んで用意する案 (A) を選んだ。
  - decision: spec を承認し、Native の実行を選んだ (既存の test の変更の承認を含む)。
  - decision: 実データの lake で `dbt build --select silver.finance` と行数の比較を実行し、一致を確かめた (完了基準 5)。
  - decision: agent が行った完了基準 2.3 の例の修正 (fixture の 2025-12-31 を足す) を承認した。
  - decision: dbt の model の description と unit test の description を日本語 (technical term は英語) で書き、その規則を文書に残すよう指示した。
  - decision: review の Minor のうち、test の並び順と dbt-project 2.2 の schema の絞り込みを直すよう指示した (2.2 の期待値の変更の承認を含む)。残り 2 件は別の feature にした。

### 2026-12-05 — feat/fixture-bronze-loader

- Feature: fixture-bronze-loader
- Goal: 使い捨ての lake に fixture の bronze を取り込む code を 1 か所にまとめ、`init.sh` の step 6 と README の block で dlt に repo の `.dlt/` を読ませない (mf-silver の review の Minor 2 件)。
- What was done:
  - dlt の docs (`search_docs`、llms.txt から辿ったページ) に `DLT_PROJECT_DIR` の記述がないことと、dlt 1.32.0 の source では効くことを調べた。
  - spec (`docs/superpowers/specs/2026-12-05-fixture-bronze-loader-design.md`) と plan (`docs/superpowers/plans/2026-12-05-fixture-bronze-loader.md`) を書いた。
  - `tests/transformation/load_fixture_bronze.py` を置いた。関数 `load_fixture_bronze(lake_dir, work_dir)` が取り込みの唯一の code で、script として実行すると telemetry を止め、`DLT_PROJECT_DIR` を消し、作業 directory を lake に移してから取り込む。
  - `dbt_helpers.load_bronze` を、signature を変えずに `load_fixture_bronze` に任せた。`init.sh` の step 6 と README の block は script を呼ぶ。
  - test `tests/transformation/test_load_fixture_bronze_script.py` (TestMain、4 件) を足した。
- Verification:
  - `bash init.sh` → exit 0 (pytest 57 passed、step 6 で unit test PASS=2、lake は残らない)
  - worktree に壊れた `.dlt/secrets.toml` を一時的に置き、元の `python -c` は exit 1 (`TomlProviderReadException`)、README の block はそのまま実行して PASS=2、lake と `DOZOU_LAKE_DIR` は残らない。置いた file は消した。
  - 同じ lake に script を 2 回実行して、どちらも exit 0。
  - branch 全体の review (fresh reviewer) → Critical なし。Important 2 件 (完了基準 4 の文言、記録の未更新) に対応した。Minor のうち 3 件 (`DLT_PROJECT_DIR` を消す、inbox の再利用、class 名) を直した。
- Commits: 4b6c938、2068cde、ae03f0e、5d94464、e3664b0、この entry の commit
- Decisions:
  - `.dlt/` の切り離しは、作業 directory を lake に移す方法にした。`DLT_PROJECT_DIR` は docs にないため (本人が選択)。
  - 環境変数と作業 directory は script の process の中だけで変える。pytest では `dbt_env` がすでに作業 directory を移している。
  - `ingestion` と fixture の import は関数の中で行う。作業 directory を移す前に dlt が設定を読まないようにするため。
- Issues:
  - dlt は `~/.dlt/` の `config.toml` と `secrets.toml` を読み続ける。壊れていれば step 6 は失敗する (spec で範囲外にした)。
  - telemetry を止める処理は test では確かめられない。subprocess が `tests/conftest.py` の設定を引き継ぐため。
  - review の Minor のうち、`dbt_helpers` の import の流儀の混在 (`from dbt_helpers` と `from tests.transformation...`) は残した。
- Next: MoneyForward の gold (`dim_*`、`fct_*`) の spec を書く (mf-silver の Next のまま)。
- Interventions:
  - decision: mf-silver の review の Minor 2 件を別の feature にすると決めた (2026-12-05、前の session)。
  - decision: `.dlt/` の切り離しを、作業 directory を lake に移す案 (A) にし、短い設計を承認した。
  - decision: 完了基準 4 の範囲を `tests/transformation/` に絞ることを承認した (完了基準の変更の承認)。

### 2026-12-06 — feat/silver-by-source

- Feature: silver-by-source
- Goal: silver の schema の単位を domain から source にし、MoneyForward の silver を `slv_finance` から `slv_money_forward` に移す (Issue #17)。
- What was done:
  - spec (`docs/superpowers/specs/2026-12-06-silver-by-source-design.md`) と plan (`docs/superpowers/plans/2026-12-06-silver-by-source.md`) を書いた。
  - `models/silver/finance/` を `models/silver/money_forward/` に移し、model 名と unit test の名前を `money_forward__` にした。macro は comment、error message、変数名だけを `unit` にした。
  - test を `test_money_forward_silver_build.py` (`TestMoneyForwardSilver`) にし、schema の期待値を `slv_money_forward` にした。`silver-by-source` の marker を足した。
  - `docs/references/data-modeling.md` と `naming.md` を、silver = source、複数の source の統合 = gold に書き直した (surrogate key の入力を含む)。
  - README の build の command を `--select silver.money_forward` にした。
- Verification:
  - `bash init.sh` → exit 0 (pytest 57 passed、step 6 で unit test PASS=2)
  - `uv run --frozen pytest tests/transformation -q` → 26 passed (test を先に変えて 8 failed を確かめてから model を移した)
  - 古い名前の grep (`slv_finance`、`finance__transactions`、`finance__asset_snapshots`) → 出力なし
  - 移行の SQL を `tmp/` の使い捨ての lake で実行 → 行数 7 = 7、6 = 6、`slv_finance` が消えた。lake は消した。
  - 実データの lake で移行 (人間): `dbt build --select silver.money_forward` PASS=7、transactions 263 = 263、asset_snapshots 170 = 170、`slv_finance` を drop した。
  - branch 全体の review (fresh reviewer、opus) → Critical なし。Important 1 件 (surrogate key の節が「統合は gold」と食い違う) を直した。
- Commits: 105a1a3、f2af2d2、9b25d77、3be391a、b87ab37、26018bb、159a6ed、2aa6b68、この entry の commit
- Decisions:
  - 同じ entity を複数の source から集める統合は gold で行う (本人が案 A を選択)。
  - silver の単位の名前は、bronze の schema と dbt の `source()` の名前にそろえる (`money_forward`)。
  - `slv_finance` からの移行は 1 回限りなので README に残さず、PR の本文とこの entry に記録する (本人の判断)。手順: `slv_money_forward` を build し、行数を bronze と比べ、`DROP VIEW dozou.slv_finance.transactions; DROP VIEW dozou.slv_finance.asset_snapshots; DROP SCHEMA dozou.slv_finance;`。
- Issues:
  - review の Minor 3 件を残した: `test_dbt_project_build.py` の parametrize の comment に「domain」が残る、naming.md に `slv_sample` が例外であることが書かれていない、行の一致の test に `silver-by-source` の marker がない。
  - `dbt_project.yml` の `models.dozou.platinum` の warning は前の feature から残っている。
- Next: MoneyForward の gold (`dim_*`、`fct_*`) の spec を書く。gold は `slv_money_forward` を読む。
- Interventions:
  - decision: Issue #17 に対応するよう指示した。
  - decision: 複数の source の統合を gold で行う案 (A) を選んだ。
  - decision: spec を承認し、Native の実行を選んだ (既存の test の名前と期待値の変更の承認を含む)。
  - decision: 実データの lake で移行を実行し、結果を伝えた (完了基準 5)。
  - rework: 1 回限りの移行の手順を README から外すよう指示した (spec の目標と完了基準 3、5 の変更の承認を含む)。

### 2026-12-06 — fix/silver-by-source-minors

- Feature: silver-by-source
- Goal: PR #21 の merge 後に、review で残した Minor 3 件を直す。
- What was done:
  - `test_dbt_project_build.py` の 2.6 の parametrize の comment の「domain」を「unit」にした。
  - `test_money_forward_silver_build.py` の行の一致の test 2 件に `silver-by-source` の 2 の marker を足した。
  - `naming.md` に、sample の model が silver = source の規則の例外であることを書いた。
- Verification:
  - `uv run --frozen pytest tests/transformation -q -m criterion` → 21 passed
  - pre-commit (black、flake8、pymarkdown) → Passed
- Commits: b5b9cc6、この entry の commit
- Decisions:
  - feature は新しく足さず、silver-by-source の続きとして記録した。assert は変えていない。
- Issues:
  - none
- Next: MoneyForward の gold (`dim_*`、`fct_*`) の spec を書く。
- Interventions:
  - decision: PR #21 の merge 後に、Minor 3 件も直すよう指示した。

### 2026-12-06 — feat/dbt-osmosis

- Feature: dbt-osmosis
- Goal: dbt-osmosis で source と model の YAML に全 column を `data_type` 付きで載せ、pre-commit で check する (Issue #18)。
- What was done:
  - spec (`docs/superpowers/specs/2026-12-06-dbt-osmosis-design.md`) と plan (`docs/superpowers/plans/2026-12-06-dbt-osmosis.md`) を書いた。scratchpad の spike で、dbt-osmosis が attach した DuckLake から column を読めること、path の規則に `{parent}` が要ることを確かめた。
  - `dbt-osmosis` を dev の依存に足し、`dbt_project.yml` に YAML の path の規則を書いた。
  - `transformation/scripts/dbt_yaml.sh` (`check` / `apply`) を書いた。`tmp/` の使い捨ての lake に fixture の bronze を取り込み、`dbt run --empty` の後に dbt-osmosis を動かす。`check` は `check_descriptions.py` で silver と gold の空の description も報告する。
  - apply で全 column と `data_type` を YAML に載せ、silver と gold の column の description を書いた。
  - pre-commit の hook `dbt-yaml` を足し、README と `data-modeling.md` に YAML の規則と手順を書いた。
- Verification:
  - `bash init.sh` → exit 0 (step 4 で `dbt-yaml` Passed、pytest 63 passed、step 6 PASS=2)
  - `uv run --frozen pytest tests/transformation/scripts -q` → 6 passed (先に `ModuleNotFoundError` で落ちることを確かめた)
  - SQL に column を足す、YAML から column を消す、description を消す → それぞれ hook が Failed、lake は残らない。apply で `probe_column` が `INTEGER` で載り、unit test の YAML は変わらない。
  - `pre-commit run dbt-yaml --files README.md` → Skipped
  - branch 全体の review (fresh reviewer、opus) → Critical 0、Important 0。Minor の hook の `files` の漏れを Important に上げて直した。
  - Minor 2 件の修正: SIGTERM で kill した `dbt_yaml.sh` が、修正前は lake を残し、修正後は残さない (どちらも exit 143)。`>` の description を 1 行にした後、YAML の全 description に「。 」が 0 件。`bash init.sh` → exit 0 (`dbt-yaml` Passed、pytest 63 passed)
  - `init.sh` の trap: step 6 の fixture の load 中に SIGTERM で kill すると、修正前は `dbt-unit-lake` が残り、修正後は残らない (どちらも exit 143)。`bash init.sh` → exit 0 (`dbt-yaml` Passed、pytest 63 passed、step 6 PASS=2)
- Commits: 84f9c13、8ee5834、2a16f2f、8409451、2349114、0634aec、6bd84ee、90e934c、f31ae18、35d3a31、この entry の commit
- Decisions:
  - 案 A (hook の中で使い捨ての lake を作る) を本人が選んだ。check は pre-commit に置く (pytest との比較を説明した上で本人が選択)。
  - dbt-osmosis が書き出した YAML の書式を正とする (本人)。
  - `data_type` は DuckDB の大文字のまま書く。description の check は `analyze docs` が description のある column も未記載と数えたので、`manifest.json` を読む Python にした。
  - `--project-dir` を相対で渡すと dbt-osmosis が `transformation/transformation/...` を作って prompt で止まるので、絶対 path と `</dev/null` にした。
  - source の YAML から消えた comment は移さなかった。source の description が同じことを言っているため。
- Issues:
  - review の Minor 2 件は、本人の指示で直した。`dbt_yaml.sh` は HUP、INT、TERM を exit に変えて EXIT の trap で lake を消す。`>` の description (model と unit test の 6 か所) は 1 行にし、`data-modeling.md` に規則を書いた。`init.sh` の step 6 の `trap` も、本人の指示で同じように直した。
  - hook は該当する commit を約 15 秒遅くする。
- Next: MoneyForward の gold (`dim_*`、`fct_*`) の spec を書く。新しい model の YAML は `dbt_yaml.sh apply` で作る。
- Interventions:
  - decision: Issue #18 に対応するよう指示した。
  - decision: YAML の目的 (人と agent の data の辞書、test の土台)、`data_type` を書くこと、bronze の description は任意とすることを決めた。
  - decision: 案 A を選び、YAML の書式の変化を許し、check を pre-commit に置くことを選んだ (pytest との違いの説明を求めた)。
  - decision: spec を承認し、Native の実行を選んだ。
  - decision: review の Minor 2 件も直すよう指示した。
  - decision: `init.sh` の step 6 の `trap` も直すよう指示した。

### 2026-12-06 — feat/ponytail (1)

- Feature: ponytail
- Goal: ponytail を project に入れ、branch 全体の review で `/ponytail-review` も実行する規則を書く (Issue #25)。
- What was done:
  - spec (`docs/superpowers/specs/2026-12-06-ponytail-design.md`) と plan (`docs/superpowers/plans/2026-12-06-ponytail.md`) を書いた。`feature_list.json` に `ponytail` (in-progress) と `ponytail-audit` (not-started) を足した。
  - `.claude/settings.json` に marketplace `ponytail` と plugin `ponytail@ponytail` を足し、`ponytail` と `dbt-agent-marketplace` に `autoUpdate: true` を付けた。
  - `.tool-versions` に `nodejs 26.12.1` を足した。ponytail の hook は `node` を使うが、asdf の shim が `No version is set for command node` で exit 126 だった。
  - `AGENTS.md` の「作業の進め方」に `/ponytail-review` の規則を、プロジェクト構成の表に ponytail と node を書いた。
- Verification:
  - `jq` で `ponytail` と `dbt-agent-marketplace` の `autoUpdate` が `true`、`ponytail@ponytail` が有効、`enabledMcpjsonServers` と `sandbox` が変更前と同じ。
  - `node --version` → `v26.12.1`
  - `bash init.sh` → exit 0 (pre-commit Passed、pytest 63 passed、step 6 PASS=2)
- Commits: 8862cac、67b29cd、b1fda3b、この entry の commit
- Decisions:
  - 案 A (branch 全体の review に `/ponytail-review` を足す) を本人が選んだ。常駐の mode は `full` のまま (本人)。
  - `.tool-versions` への `nodejs` の追加は spec にないが、hook を動かすための最小限の修正として行った。
- Issues:
  - plugin はこの session では読み込まれないので、plan の Task 2 (`/ponytail-review` を含む review と完了の記録) は新しい session で行う。
- Next: 新しい session で ponytail が `full` で起動することを人間が確かめ (完了基準 3)、plan の Task 2 を行う。
- Interventions:
  - decision: Issue #25 に対応するよう指示した。
  - decision: 常駐の mode を `full` のままにすることを選んだ。
  - decision: 案 A を選んだ。
  - decision: `dbt-agent-marketplace` も自動更新にするよう指示し、spec を承認した。
  - decision: Native の実行を選んだ。

### 2026-12-06 — feat/ponytail (2)

- Feature: ponytail
- Goal: plan の Task 2。branch 全体の review と `/ponytail-review` を行い、完了を記録する。
- What was done:
  - 人間が新しい session で、ponytail が `full` で起動し `/ponytail-review` が使えることを確かめた (完了基準 3)。
  - superpowers の branch 全体の review (fresh reviewer、opus) と `/ponytail-review` (branch を対象) を同じ時点で実行した。
  - `feature_list.json` の `ponytail` を `pass` にした。
- Verification:
  - `bash init.sh` → exit 0 (pre-commit Passed、pytest 63 passed、step 6 PASS=2)
  - superpowers の review → Critical 0、Important 0、Minor 4
  - `/ponytail-review` → Must fix 0、Should fix 0、Nice to have 1、Verdict: Ship
- Commits: この entry の commit
- Decisions:
  - review の指摘はどれも直さず、次のとおり記録した。
  - `/ponytail-review` の Nice to have: README のセットアップの手順に、asdf での nodejs の install がない。別の machine で clone すると hook が動かない。
  - superpowers の Minor 1: global の `~/.tool-versions` が未 install の `nodejs 26.10.0` を指すので、repo の外では node が動かない。user の環境なので scope 外。
  - superpowers の Minor 2: `init.sh` は node を確かめないので、node がなくても exit 0 になる。
  - superpowers の Minor 3: AGENTS.md の「他の規則を優先する」は、指摘を直すときに限った文言で、常駐の mode での実装には効かない。
  - superpowers の Minor 4: SubagentStart の hook が superpowers の reviewer にも ponytail を注入する。今回の review では、reviewer が行数の削減に偏った様子はなかった。
- Issues:
  - none
- Next: `ponytail-audit` (repo 全体に `/ponytail-audit` をかけ、指摘を直す) の spec を書く。
- Interventions:
  - decision: 新しい session で ponytail の起動と `/ponytail-review` を確かめた (完了基準 3)。

### 2026-12-06 — feat/ponytail (3)

- Feature: ponytail
- Goal: PR #27 の review を受け、README の nodejs の手順を直し、人間が上げた nodejs の version を取り込む。
- What was done:
  - README の「新しい環境での setup」を、`asdf install` で `.tool-versions` の uv と nodejs を入れる手順にした (`/ponytail-review` の Nice to have の修正)。
  - 人間が `.tool-versions` の nodejs を 26.12.1 から 26.14.0 に上げた (26.12.1 に脆弱性があったため)。
- Verification:
  - `node --version` → `v26.14.0`
  - `bash init.sh` → exit 0 (pytest 63 passed、step 6 PASS=2)
- Commits: この entry の commit
- Decisions:
  - 過去の spec、plan、progress の entry の `26.12.1` は、その時点の記録として残した。
- Issues:
  - none
- Next: `ponytail-audit` の spec を書く。
- Interventions:
  - decision: README の nodejs の手順も直すよう指示した。
  - rework: nodejs を脆弱性のない 26.14.0 に上げた (本人が `.tool-versions` を変更)。

### 2026-12-06 — feat/ponytail-audit

- Feature: ponytail-audit
- Goal: repo 全体に `/ponytail-audit` をかけ、本人が選んだ指摘を直す (Issue #25)。
- What was done:
  - `/ponytail-audit` を repo 全体 (`.claude/worktrees/` を除く) にかけた。Must fix 0、Should fix 4、Nice to have 3、小さいので外したもの 2 (既定の lake の path が 3 か所にあること、同じ ID の行が 1 行にまとめられること)。Verdict は healthy。空の ID は scratchpad の使い捨て lake で再現した (dlt の normalize で `NormalizeJobFailed`、新しい lake に `dozou.sqlite` ができる、直した file での再実行は 7 行で成功)。
  - spec `docs/superpowers/specs/2026-12-06-ponytail-audit-design.md` と plan `docs/superpowers/plans/2026-12-06-ponytail-audit.md` を書いた。
  - 指摘 1: `_parse_id` を足し、空の `ID` を `MoneyForwardFormatError` (file 名、行番号、列名) で弾く。指摘 7: `classify_file` の `name = file_name` を削った。
  - 指摘 2: 使い捨ての lake の処理を `transformation/scripts/throwaway_lake.sh` (`throwaway_lake_create`、`throwaway_lake_build`) にまとめ、`init.sh` と `dbt_yaml.sh` から `source` する。
  - 指摘 3: `dbt_helpers.load_bronze` を削り、3 つの test file が `load_fixture_bronze` を直接呼ぶ。
  - 指摘 6: `dbt_project.yml` の `dbt init` の comment と `*-paths` を削り、空の `analyses/`、`seeds/`、`snapshots/`、`tests/` を削った。
- Verification:
  - `bash init.sh` → exit 0 (pytest 64 passed、step 6 PASS=2)、`ls tmp | grep -c lake` = 0。
  - `uv run --frozen pytest tests/ingestion/test_money_forward_parse.py -k id_is_empty` → 実装前 FAIL (`DID NOT RAISE`)、実装後 PASS。
  - `dbt_yaml.sh check` exit 0、`probe_column` を足して exit 1、`init.sh` の step 6 を単独で unit test の expect を変えて exit 1 (FAIL 1)、`init.sh` 全体も同じ変更で exit 1。どの後も `ls tmp | grep -c lake` = 0。`dbt_yaml.sh apply` exit 0 で何も書き換えなかった。
  - `dbt ls` の出力が Task 4 の前後で同じ (16 node)。
  - `grep -rn "load_bronze\b" tests` → 何も出ない。
- Commits: 0f4d92f、2b90ec1、fc9d63b、a87bc3b ほか docs の commit
- Decisions:
  - 指摘 4 (`sqlfluff`、`sqlfluff-templater-dbt` が未使用) は残す。本人の判断で、使う予定がある。
  - 指摘 5 (lake を ATTACH する helper が ingestion と transformation に 1 つずつ) は見送る。directory をまたいだ helper の共有は `.claude/rules/pytest.md` が決めておらず、違い (`READ_ONLY`) もある。
  - plan の Task 3 は呼び出し元を 2 file としていたが、`test_dbt_project_build.py` も呼んでいたので同じように直した。
  - 空白だけの ID は spec の「空」に入らないので弾かない。
- Review:
  - superpowers の reviewer (opus): Critical 0、Important 0、Minor 2 (見送り): `throwaway_lake.sh` の EXIT trap は exit 時に `$lake` を読むので、呼ぶ側が後で `lake` を代入し直すと別の directory を消す。`throwaway_lake_create` は呼ぶ側の trap を上書きする。どちらも今の呼び出し元には当たらない。
  - `/ponytail-review`: 指摘なし、Verdict: Ship。
- Issues:
  - none
- Next: PR の review を受ける。
- Interventions:
  - decision: 直す指摘を選んだ (1、2、3、6、7 を直す、4 の SQLFluff は残す、5 は見送る)。
  - decision: spec を承認し、実行方法に Native を選んだ。

### 2026-12-06 — feat/sqlfluff

- Feature: sqlfluff
- Goal: SQLFluff で dbt model の SQL を lint し、pre-commit で check する (Issue #24)。
- What was done:
  - spec `docs/superpowers/specs/2026-12-06-sqlfluff-design.md` と plan `docs/superpowers/plans/2026-12-06-sqlfluff.md` を書いた。本人は dbt templater の案 (A) を選んだ。
  - `.sqlfluff` (duckdb、dbt templater、120 文字、CP01-CP05 を小文字) と pre-commit の hook `sqlfluff` を足し、`sample__examples.sql` の違反を直した (`t.i`、`label` の行だけ `-- noqa: RF04`)。
  - review で、`templater = dbt` が dbt-osmosis の依存の dbt-core-interface の templater に解決されていることがわかった (同じ名前 `dbt` で登録され、SQLFluff は選べない)。調査 (`tmp/research/reports/`、git の管理外) の推奨に従い、dbt-osmosis を `yaml` group に移して `.venv-yaml` で動かし、spec に追記した。
  - 公式の templater は compile で lake を ATTACH するので、`transformation/scripts/sqlfluff.sh` が使い捨ての lake で lint する。hook は毎回すべての model を lint し、`.sqlfluff`、`pyproject.toml`、`uv.lock`、script の変更でも動く。
  - templater が `sqlfluff_templater_dbt` であることを確かめる test を足した。README と AGENTS.md を直した。
- Verification:
  - `bash init.sh` → exit 0 (sqlfluff Passed、dbt YAML Passed、pytest 65 passed、step 6 PASS=2)。
  - CP01、CP03、LT05 の違反を入れて hook が exit 1、README だけなら Skipped、`.sqlfluff` で動く、どの後も `ls tmp | grep -c lake` = 0。
  - `tests/test_sqlfluff_config.py` は dbt-osmosis が `.venv` にあると FAIL、`uv sync --frozen` の後に PASS。
  - `bash transformation/scripts/dbt_yaml.sh check` → exit 0。
- Commits: adbaa91、1ad91a0、0c11a5d、7f32490、9df3285、76f63ca、d995d26 ほかこの entry の commit
- Decisions:
  - 完了基準 3 を「lake が作られない」から「`tmp/` に lake が残らない」に変えた。最初の版は dbt-core-interface の templater での観察だった。本人の確認を PR で求める。
  - macro は dbt templater が lint しないので対象外にした。
  - re-review の Minor 2 (script を通さない `uv run sqlfluff` は実データの lake を ATTACH する) は README に 1 文足して直した。
- Review:
  - 最初の whole-branch review (opus): Critical 0、Important 1 (templater の衝突、追記で直した)、Minor 4。
  - `/ponytail-review`: Should fix 1 (hook が `.sqlfluff` などの変更で動かない、直した)。Verdict: fix 1 first。
  - 修正の re-review (opus): Critical 0、Important 0、Minor 5。見送った 4 件:
    - sqlfluff hook の trigger に macro、`dbt_project.yml`、`profiles.yml`、model の YAML が入っていない。→ PR #29 で本人の指示により直した。
    - `sqlfluff.sh` は dbt の生成物を `transformation/target` に書く (手での dbt の partial parse が無効になり得る)。
    - plan の Task 3 Step 1 が README の禁じる `uv run --group yaml` を使う (直後に `uv sync` する)。→ PR #29 で本人の指示により直した。plan の手順を使い捨ての venv での確認に変え (scratchpad の venv で FAIL、main の `.venv` で PASS を確かめた)、README に戻し方 (`uv sync --frozen`) を足した。
    - 新しい machine では、最初の dbt-yaml hook で `yaml` group を取りに network を使う。
- Issues:
  - none
- Next: PR の review を受ける。
- Interventions:
  - decision: Issue の意図 (統一性と表記揺れを揃える linter) を答えた。
  - decision: dbt templater の案 (A) を選び、spec と plan を承認し、Native の実行を選んだ。
  - decision: templater の衝突の解決策の調査を依頼し、推奨案 (dbt-osmosis を `.venv-yaml` に分ける) を選んだ。
  - decision: re-review の Minor 1 (hook の trigger) と 3 (plan の手順) を直すよう指示した。`pre-commit run sqlfluff --files` で macro、`dbt_project.yml`、`profiles.yml`、model の YAML は Passed、README と `dbt_yaml.sh` は Skipped。

### 2026-12-08 — feat/finance-gold

- Feature: finance-gold
- Goal: MoneyForward の silver から `gld_finance` の dim と fact を作る (Issue #19)。最初に見たいのは月ごと・分類ごとの支出と資産の推移。
- What was done:
  - spec `docs/superpowers/specs/2026-12-07-finance-gold-design.md` と plan `docs/superpowers/plans/2026-12-08-finance-gold.md` を書いた。
  - `gld_finance.dim_category` (大項目と中項目の組、key は macro `category_key` の hash)、`fct_transactions` (振替と計算対象外を除く明細、`transaction_month` 付き)、`fct_asset_snapshots` (`is_latest_in_month` の行を 7 種類の縦持ちに) を table で作った。unit test 3 つと pytest `tests/transformation/test_finance_gold_build.py` を足した。
  - sample の model (`slv_sample`、`gld_sample`) と unit test を消し、`test_dbt_project_build.py` の test を `gld_finance` に付け替えた。`table_type` と `gold_rows` を `dbt_helpers.py` の共通の helper にした。
  - naming.md に `<出来事>_month` を足し、sample の例外を消した。README の build の command を silver と gold にした。
- Verification:
  - `bash init.sh` → exit 0 (pytest 76 passed、step 6 unit test PASS=4)、`ls tmp | grep -c lake` = 0。
  - 完了基準 3: unit test の期待値 (points の 7 → 8) を壊して step 6 を bash で実行 → exit 1 (FAIL 1)、lake は残らない、戻した。
  - 完了基準 4: sample の grep が何も出力しない。
  - 完了基準 6 (本人、2026-12-09): 実データの lake で build PASS=21、`fct_transactions` 224 = silver 224、`fct_asset_snapshots` 980 = 7 × 140、可視化の 2 つの query が結果を返した。
  - review の修正: `not is_transfer` を外すと unit test が FAIL、`category_key` を `md5(coalesce||'|'||coalesce)` にすると `test_keys_categories_apart_when_their_parts_join_alike` が FAIL、どちらも戻して PASS。
- Commits: 4f072d2、fb9517f、d11cb41、25e2808、92977f7、d4daa62、9e418cf、bcf8ec0、4ca2b88 ほかこの entry の commit
- Decisions:
  - model の形は最小の star schema (A)。日付、金融機関、資産の種類の dim は作らない。
  - incremental は検討の後に見送り、3 つとも table にした (本人、2026-12-08)。経緯と退けた案は spec の Approaches にある。
  - 実行方法は Native を選んだ。task が前の task の model に順に依存し、分けて渡す利点が小さいため。
  - dbt-project 2.3 (parquet の file) の対象を、spec の `fct_transactions` ではなく `fct_asset_snapshots` にした。DuckLake は小さい table を catalog に inline する (使い捨ての lake で 5 行 → file 0、28 行 → file 1)。fixture の `fct_transactions` は 5 行のため。本人の確認を PR で求める。
  - 完了基準 3 は README の block ではなく init.sh と同じ bash で実行した。最初に zsh で `throwaway_lake.sh` を source したら、関数の EXIT trap が関数を抜けた時点で動き、lake が 1 つ残った (消した)。
- Review:
  - whole-branch review (opus): Critical 0、Important 2 (振替の条件と key の分離を守る test がない、どちらも直した)、Minor 6。Minor 1 (test の並び順) と 2 (finance-gold 2.1 の marker) は pytest rules の違反なので直し、3 も直した。見送った 3 件:
    - `reload_bronze` が `load_fixture_bronze` の inbox と pipelines の置き場所に依存する。
    - 定数 `ASSETS` が他の定数と離れている。
    - `unpivot` は NULL の値を落とす。今は `_parse_int` が空の金額を拒むので起きない。
  - `/ponytail-review`: 指摘なし。Verdict: Ship。
- Issues:
  - none
- Next: PR の review を受ける。
- Interventions:
  - decision: 最初に見たいもの (月ごと・分類ごとの支出、資産の推移) を答え、model の形 A を選んだ。
  - decision: incremental を検討し、var `months` で月を指定する形と fact をそろえる方針を出した後、table にすることを選んだ。
  - decision: spec と plan を承認し、実装を始めるよう指示した。
  - permission: 完了基準 6 として、実データの lake で dbt build (PASS=21) と行数の query を実行した (6.1: 224 = 224、6.2: 980 = 980、6.3: 14 行と 980 行)。

### 2026-12-11 — feat/secret-scan

- Feature: secret-scan
- Goal: commit の時点で secret と実データの CSV の混入を止める (Issue #32)。repository の visibility の検討で、混入を止める仕組みがないと分かったため。
- What was done:
  - spec `docs/superpowers/specs/2026-12-11-secret-scan-design.md` と plan `docs/superpowers/plans/2026-12-11-secret-scan.md` を書いた。
  - `.pre-commit-config.yaml` に `betterleaks` (brew の binary、`language: system`) と `reject-data-csv` (`language: fail`、`tests/fixtures/` の外の `.csv` を拒否) を足した。pytest `tests/test_pre_commit_config_hooks.py` を足した。
  - README の setup に `brew install betterleaks`、AGENTS.md の表に 2 つの check を足した。
  - 2026-11-23 に入れた local の `.git/hooks/pre-commit.legacy` (gitleaks) を、本人が削除した。
- Verification:
  - `bash init.sh` → exit 0 (betterleaks Passed、pytest 83 passed、step 6 PASS=4)。
  - 完了基準 1: pytest 7 passed。hook を足す前は 7 件とも FAIL。
  - 完了基準 2: legacy hook の削除後、実際の repo で実行時に作った `ghp_` の token を staged にして `git commit` → exit 1、betterleaks が `github-pat` を検出、値は REDACTED、gitleaks の出力なし。file は戻した。
  - 完了基準 3: `betterleaks git . --redact` → no leaks found (約 1.18 MB)。
- Commits: 2a2a5ce、42c2acc、541af73、e6fc626、e15f7ba、7382e30 ほかこの entry の commit
- Decisions:
  - CSV は `tests/fixtures/` の外をすべて拒否する (本人、2026-12-11)。名前の揺れや今後のデータソースにも効くため。
  - betterleaks は brew + `language: system` にし、version は固定しない (本人、2026-12-11)。golang の hook は初回に Go の toolchain と network が要るため。
  - hook の entry を、公式の default branch のもの (`stdin --git-diff`、v2 の rc 向け) から v1.10.1 の tag のもの (`git --pre-commit --staged`) に変えた。brew の v1.10.1 に `--git-diff` がなく exit 126 になったため。spec と plan も直した。
  - legacy の gitleaks の hook は移行後に削除する (本人、2026-12-11)。
  - 実行方法は Native を選んだ。task が 3 つで、hook の設定と文書だけの小さな変更のため。
- Review:
  - whole-branch review (opus): Critical 0、Important 0、Minor 5。pytest rules の違反の 2 件 (file 名に観点がない、CSV でない case に marker) を直した。見送った 3 件:
    - CSV の test は message に `tests/fixtures/` があることだけを見ている。
    - betterleaks がないと init.sh が "Executable not found" で失敗し、README を案内しない。
    - brew で v2 に上がると hook の entry を直す必要があるかもしれないことを書いていない (fail closed)。
  - `/ponytail-review`: Should fix 1 (test が `~/.cache/pre-commit` に書く) を `PRE_COMMIT_HOME` で直した。
- Issues:
  - betterleaks の version を固定していない。brew で v2 になったら hook の entry を確かめる。
- Next: PR の review を受ける。repository を private にするかは別に判断する。
- Interventions:
  - decision: CSV の拒否の基準 (fixtures の外をすべて) と、betterleaks の install の方法 (brew + system) を選んだ。
  - decision: spec を承認し、legacy の gitleaks の hook を移行後に削除すると決めた。plan を承認し、実装を指示した。
  - permission: sandbox から書けない `.git/hooks/pre-commit.legacy` を本人が削除した。

### 2026-12-12 — feat/35-claude-security

- Feature: claude-security
- Goal: 認証情報と実データを agent の Bash と Read tool から読めなくし、security の review を flow に入れる (Issue #35)。
- What was done:
  - spec `docs/superpowers/specs/2026-12-12-claude-security-design.md` と plan `docs/superpowers/plans/2026-12-12-claude-security.md` を書いた。
  - `.claude/settings.json` で sandbox を必須にし、読み取りと、sandbox を通らない tool を deny に入れた。security-guidance を入れ、agentic review を止めた。
  - `.claude/claude-security-guidance.md`、AGENTS.md、README.md を書いた。
  - HOME を移す test (`test_load_fixture_bronze_script.py`) から、install 済みの DuckDB extension を参照するようにした。
  - PR <https://github.com/soonraah/dozou/pull/36> を作った。
- Verification:
  - 設定を最後に適用して再起動した後の session で、完了基準 1 から 7 を確かめた。結果は `feature_list.json` の `evidence` にある。
  - `bash init.sh` → exit 0 (pytest 83 passed)、`tmp/` に lake なし。記録の commit (bc2b063) の後にも確かめた。
  - `git push --dry-run`、`git fetch origin --dry-run`、`git push -u origin HEAD --dry-run`、`GIT_TRACE=0 git fetch origin`、`git -c color.ui=never fetch origin` → sandbox の中で失敗 (128)。例外は完全一致だけに効く。
- Commits: 0c2d733、6517ec6、cd06cee、23c6dc2、444532d、8eeb71f、751ee5d、4b345ee、f8dd17d、およびこの entry の commit
- Decisions:
  - 実行方法は Native を選んだ。task が設定の適用と再起動に順に依存し、分けて渡す利点がないため。
  - pytest の test は足さない。spec が専用の test を作らないと決めているため。設定が後で緩んでも、pytest では気付けない。
  - sandbox の外で動く git を、`git push *` の形から `git fetch origin`、`git push`、`git push -u origin HEAD` に固定した (本人が承認)。
- Review:
  - whole-branch review (opus): Critical 0、Important 1、Minor 4。`/security-review` の HIGH と `/ponytail-review` の唯一の指摘も、Important と同じ箇所である。
  - Important (直した): `git push *` の例外では、省略した option や local の repo への push で、任意の program を sandbox の外で実行できる。command を固定し、効かない deny 3 件を消した。
  - Minor のうち、文書が設定とずれていた 1 件は直した。見送った 3 件は、影響が小さいため後に回した:
    - test の helper が `~/.duckdb/extensions` の有無を確かめずに link し、`mkdir` に `exist_ok` がない。
    - DuckDB を上げた後は sandbox の外で `init.sh` を実行する必要があることを、README に書いていない。
    - `tmp/data` の rule は checkout の directory 名が `dozou` であることが前提だが、README に書いていない。
  - security-guidance の MEDIUM (消した git の deny を戻す) は見送った。省略形で迂回でき、例外が完全一致であることを確かめたため。
- Issues:
  - 固定した git の command も、実行した repo の config と hook に従う。agent が作った別の repo で実行すると、sandbox の外で program が動き得る。ほかのリスクは spec の「残るリスク」にある。
- Next: PR の review を受ける。本人が 3 つの `claude-deny-probe.txt` を消す。
- Interventions:
  - decision: 漏洩を止める方式 A、P0 の 4 件の扱い、agentic review を止めることを選び、spec を承認した。
  - permission: `.claude/settings.json` と `.claude/settings.local.json` の適用、plugin の install、probe の配置、Claude Code の再起動を行った。
  - permission: `~/.dbt-osmosis` の書き込みと git の option の deny を足した設定を適用し、再起動した。
  - permission: DuckDB の extension を参照する test の変更を承認した。
  - decision: git の例外を完全一致に固定する案を承認し、適用して再起動した。

### 2026-12-12 — docs/todoist-api-research

- Feature: none (docs のみ)
- Goal: Todoist のデータを API で取り込む設計の前に、API の仕様を調べる。設計と方針の決定は、この session の範囲に含めない (本人の指示)。
- What was done:
  - `docs/references/api/todoist.md` に、接続、取れるデータ、Beginner プランでの制約、未確認のことを書いた。
  - AGENTS.md の構成の表に `docs/references/api/` を足した。
- Verification:
  - 作業前の `bash init.sh` → 最後の案内まで表示 (dbt unit test PASS=4)。exit code は確かめていない。
  - 公式 docs に埋め込まれた OpenAPI 定義と、応答の key、タスクとコメントと操作ログの列を照合した。
  - `uv run --frozen pymarkdown scan docs/references/api/todoist.md` → 指摘なし。
- Commits: この entry の commit
- Decisions: none
- Issues:
  - token を使った呼び出しはしていない。確かめる項目は文書の「未確認のこと」にある。
  - 2019-01-20 より前の操作ログは 2027-01-31 以降に削除される。残すなら 2027-01-24 までに本人がコピーを請求する。
- Next: 取り込みの設計 (brainstorming → spec) を別の session で始める。
- Interventions:
  - decision: 調査結果の置き場所と、この session を調査までにすることを指示した。プランが Beginner であることを伝えた。

### 2026-12-12 — docs/dbt-agent-skills

- Feature: none (docs のみ)
- Goal: plugin `dbt@dbt-agent-marketplace` の有用な skill を選び、dbt の作業で使うよう AGENTS.md に指示を足す。
- What was done:
  - plugin 1.6.0 の skill 12 個の用途を見て、4 個を選び、AGENTS.md の「作業の進め方」に足した。
  - skill の既定と repo の規則が食い違う点 (command の形と lake、unit test と YAML の書き方、model の version) では、repo の文書を優先すると書いた。
- Verification:
  - 編集の前の `bash init.sh` → exit 0 (dbt unit test PASS=4)
  - `uv run --frozen pymarkdown scan AGENTS.md claude-progress.md` → 指摘なし
  - 編集の時点では、`~/.claude/plugins/installed_plugins.json` に `dbt@dbt-agent-marketplace` がなく、skill の一覧にも `dbt:` がなかった。
  - 本人の install の後、`installed_plugins.json` に project scope の 1.6.0 が記録された。同じ session の Skill tool では `dbt:running-dbt-commands` は `Unknown skill` のままである。
- Commits: この entry の commit
- Decisions:
  - `maintaining-dbt-documentation` は、dbt-osmosis と `check_descriptions.py` の flow と重なるので選ばない。
  - 残りは、dbt platform、dbt v2、Semantic Layer、mesh など dozou で使わない機能向けなので選ばない。
- Issues:
  - 新しい session での skill の読み込みは確かめていない。
  - install の記録の `projectPath` は main の checkout だけである。worktree の session でも skill が読み込まれるかは確かめていない。
- Next: 新しい session (main の checkout と worktree) で `dbt:` の skill 4 個が読み込まれることを確かめる。
- Interventions:
  - decision: 有用な skill を使う指示を作業手順に足すよう指示した。
  - permission: plugin `dbt@dbt-agent-marketplace` を project scope で install した。

### 2026-12-12 — docs/worktree-all-changes

- Feature: none (docs のみ)
- Goal: 文書や設定だけの変更でも worktree を使うよう、AGENTS.md の規則を直す。
- What was done:
  - AGENTS.md の「code の変更は git worktree の上で行う」を、repo の file の変更すべてを対象にする文に直し、worktree を作れないときは人間に依頼すると書いた。
- Verification:
  - 編集の前に worktree の中で `bash init.sh` → exit 0 (pytest 83 passed、dbt unit test PASS=4)
  - `uv run --frozen pymarkdown scan AGENTS.md claude-progress.md` → 指摘なし
- Commits: この entry の commit
- Decisions:
  - 文書だけの変更も例外にしない。同じ日の `docs/dbt-agent-skills` の作業で、agent が「code の変更」に文書は含まれないと解釈し、main の checkout で編集したため。
- Issues:
  - sandbox の中の `git branch -m` は、branch の名前を変えた後、`.git/config` を更新できずに error を出す。
  - `docs/dbt-agent-skills` も `claude-progress.md` の末尾に entry を足しているので、後から merge する方で conflict する。両方の entry を残す。
- Next: PR の review を受ける。
- Interventions:
  - rework: worktree を使わなかった理由を尋ね、規則を直すよう指示した。

### 2026-12-13 — docs/todoist-ingest-scope

- Feature: none (docs のみ)
- Goal: Todoist の API から取り込むデータの範囲を決める。
- What was done:
  - 見たいものと、後から取れなくなるデータから、取り込む範囲を決めた。
  - 列、型、件数だけを表示する読み取り専用の script を scratchpad に作り、本人が実際の API で実行した。script は commit していない。
  - 実測した結果と取り込む範囲を `docs/references/api/todoist.md` に書いた。結果で置き換わった third-party の情報と出典は消した。
- Verification:
  - worktree の中で `bash init.sh` → 1 回目は exit 1。pre-commit の `dbt-yaml` が「files were modified by this hook」で失敗した。YAML に差分はなく、実行中に agent が文書を編集したためとみられる。編集を止めて再実行 → exit 0 (pytest 83 passed、dbt unit test PASS=4)
  - script は、架空の応答に入れた目印の文字列が出力に出ないことを確かめてから渡した。
  - `uv run --frozen pymarkdown scan docs/references/api/todoist.md claude-progress.md` → 指摘なし
- Commits: この entry の commit
- Decisions:
  - 範囲は、操作ログ、統計、未完了タスク、プロジェクト、セクション、label、完了タスクにする。コメントなどは除く (本人が案から選択)。
  - bronze は毎日の全量を残し、SCD type 2 は gold で必要になったときに作る。全量から作り直せるためである。
  - repo は公開なので、account の件数は粗い値だけを文書に書く。
- Issues:
  - Beginner の操作ログは直近 7 日分しか取れない。定期の取得が動くまで、繰り返しタスクの完了の記録は 1 日分ずつ取れなくなる。
  - 未確認のことは文書の「未確認のこと」にある。
- Next: 取得の方法と table の設計を決めて spec を書く。操作ログの保存を優先する。
- Interventions:
  - decision: 見たいものを伝え、取り込む範囲の案を選んだ。label などを SCD2 の dimension にする案について意見を求めた。
  - decision: 方針を固める前に、実際の API で取れるデータを試すよう提案した。
  - by-design: 本人の token で確認用の script を実行し、出力を貼った。

### 2026-12-13 — feat/41-todoist-ingest

- Feature: todoist-ingest (pass)
- Goal: Todoist のデータを dlt で bronze に取り込む (Issue #41)。
- What was done:
  - spec `docs/superpowers/specs/2026-12-13-todoist-ingest-design.md` と plan `docs/superpowers/plans/2026-12-13-todoist-ingest.md` を書いた。
  - `ingestion/todoist.py` に、対象日の指定、fetch (API → raw file)、load (raw file → `brz_todoist`) を作った。
  - README.md に手順を足し、`docs/references/api/todoist.md` の取り込み方を対象日ごとの形に直した。
- Verification:
  - `bash init.sh` → exit 0 (pytest 158 passed、dbt unit test PASS=4)。完了基準 1 から 5 を満たす。
  - 基準 3.9 の test は、dlt の作業 directory を固定した code で失敗し、今の code で通ることを確かめた。
  - 基準 6 (本人、2026-12-13): 2026-01-01 から 2026-12-12 までを load し、7 つの table の行数が出た。同じ日に日付の指定なしで実行し直し、`productivity_stats`、`activities`、`completed_tasks` を含む全 table の行数が変わらなかった。agent は実際の API を呼んでいない。
- Commits: e739914、dd77f84、34893c4、e713ee6、a919980、0c3d365、69b2e85、cf20e17、e6d4bd1、5361ab4、f49d3ed、この記録の commit
- Decisions:
  - API の応答を raw file に保存してから load する (本人)。変換の誤りを後から直せ、定期実行に移りやすいため。
  - 1 日が終わった後に、日付を指定してその日の分を処理する。初回は 2026-01-01 から (本人)。
  - 実行方法は Native を選んだ。1 つの module を順に育てる task で、分けて渡す利点が小さいため。
  - dlt の作業 directory は run ごとに作る。失敗した package が残ると、dlt は次の run でそれだけを load し、渡したデータを無視するため。
- Review:
  - whole-branch review (opus): Critical 0、Important 1、Minor 5。すべて直した。Important は、途中で止まった fetch を再開すると、先に保存した日が load されないまま気付けないことだった。止まった日付を表示し、README に再開の手順を書いた。
  - `/security-review`: High 0、Medium 0。参考の指摘 (改行を含む token が error に出る) は直した。
  - `/ponytail-review`: Must fix と Should fix はなし。Nice to have 1 件 (途中で失敗すると、操作ログが取れなかった日を表示しない) は直した。
- Issues:
  - offline の端末での完了が後から過去の日時で届くと抜ける。実際に起きるかは未確認である。
  - 操作ログの `extra_data` にコメントの本文が入りうる。
  - 本人が初回の取り込みを実行した。fetch は成功したが、`activities.id` が 64 bit に収まらない整数だったため、load が検証で失敗した (lake は変わっていない)。spec と `todoist.md` は整数 (bigint) としていた。`id` と、同じ種類の `extra_data_id` を text に変え、fixture の `id` も 64 bit を超える値にした。raw file から load し直せば済む。
  - 実際の応答に、取り込んでいない key が 2 つあった (`labels.order`、`projects.public_access`)。本人の判断で足した。型は名前から決め (bigint、bool)、本人が実データの load で成功を確かめた。
- Next: PR 42 を merge する。
- Interventions:
  - rework: agent が古い `todoist.md` を前提に説明したので、読んだかを尋ねた。agent は作業の開始時に remote を確かめておらず、PR 40 を見落としていた。
  - decision: 全部を 1 つの spec で作ること、raw file を経由することを選んだ。
  - decision: 完了タスクの範囲と、日付を指定して実行することを指示し、spec を承認した。
  - decision: plan を承認し、実装を指示した。
  - decision: `activities.id` を DuckDB の `UBIGINT` で持てないかを尋ねた。dlt に符号なし整数の型がないことを確かめ、text のままにすると決めた。
  - decision: `labels.order` と `projects.public_access` を取り込むと決めた。

### 2026-12-13 — docs/weekly-review-2026-12-13

- Feature: none (docs のみ)
- Goal: agent-harness の戦略テストの 3 回目の振り返りを行う。
- What was done:
  - 2026-12-06 の振り返りより後に pass した 4 feature の介入とやり直しを、progress と transcript を突き合わせて集計した。
  - `docs/strategies/agent-harness/03-refinement.md` の学びのログと摩擦の在り処に書いた。
  - AGENTS.md に、spec の承認の後は plan の承認を待たずに実装に進む規則を足した。
- Verification:
  - 編集の前に worktree の中で `bash init.sh` → exit 0 (dbt unit test PASS=4)
  - `uv run --frozen pymarkdown scan AGENTS.md claude-progress.md docs/strategies/agent-harness/03-refinement.md` → 指摘なし
- Commits: この entry の commit
- Decisions:
  - plan の承認を待たない (本人)。戦略で人間が行うのは spec の承認だけのためである。
  - 終了条件「3 機能続けて同じ種類の介入」を文字どおりには満たしたが、診断には戻らない。`activities.id` の不具合はやり直しに数えない。どちらも agent が案を示し、本人から異論はなかった。
- Issues:
  - 新しい規則が `writing-plans` の指示より優先されるかは、次の feature で確かめる。
- Next: PR の review を受ける。
- Interventions:
  - decision: plan の承認を待たずに進めると決めた。

### 2026-12-13 — chore/cleaning-up-merged-branches-skill

- Feature: none (harness の skill のみ)
- Goal: merge の後の片付けを、sandbox の設定を緩めずに agent ができるようにする。
- What was done:
  - project の skill `.claude/skills/cleaning-up-merged-branches/SKILL.md` を作った。
  - AGENTS.md の構成の表に `.claude/skills/` を足した。
  - `pyproject.toml` の pymarkdown の設定で front matter を読めるようにした。
- Verification:
  - 編集の前に worktree の中で `bash init.sh` → exit 0
  - 同じ手順を PR 44 の片付けで手作業で試した。`ExitWorktree` の `remove` は、branch を切り替えていたため一度断り、`discard_changes: true` で成功した。
  - `uv run --frozen pre-commit run --all-files` → exit 0。front matter の設定の前は、pymarkdown が SKILL.md の front matter を見出しの崩れとして失敗した
- Commits: この entry の commit
- Decisions:
  - 範囲は merge の後の片付けだけにした (本人)。PR の前の終了手順は、呼び忘れを避けるため AGENTS.md に残す。
  - 本人だけが呼べる設定 (`disable-model-invocation`) にし、呼んだことを削除の了承とみなす。
  - subagent を使った skill の test はしていない。`ExitWorktree` は worktree を作った session でしか動かないので、この PR の片付けで確かめる。
- Issues:
  - skill としての実行は、まだ確かめていない。
- Next: PR の merge の後に `/cleaning-up-merged-branches` を実行し、片付けが通るかを確かめる。
- Interventions:
  - decision: 片付けを AGENTS.md ではなく skill にすること、命名の基準、範囲を決めた。
  - decision: pymarkdown の front matter の設定を足すことを承認した。

### 2026-12-13 — fix/cleanup-skill-protected-files

- Feature: none (harness の skill のみ)
- Goal: skill `cleaning-up-merged-branches` で、sandbox が守る file を含む変更でも main を安全に進められるようにする。
- What was done:
  - 手順 3 で、main に入る変更に sandbox が書き込みを止める file があるかを先に調べ、あれば merge せずに本人に command を示すようにした。
- Verification:
  - 編集の前に worktree の中で `bash init.sh` → exit 0
  - main の checkout で、git が管理する file を書き込み用に開けるかを調べた (内容は変えていない)。開けなかったのは `.claude/settings.json`、`.claude/skills/`、`.mcp.json` だった。`.claude/hooks` は今は無いが、sandbox の設定で禁止されている。
  - 足した `git diff` は、PR 45 の範囲 (16e6508..24f31c2) で SKILL.md を、PR 44 の範囲 (4e9ccb4..16e6508) で何も出力しなかった。
- Commits: この entry の commit
- Decisions: none
- Issues:
  - sandbox が守る path が増えたら、手順 3 の一覧も直す必要がある。
  - `/cleaning-up-merged-branches` として呼べるかは、まだ確かめていない。PR 45 の片付けは、SKILL.md の手順を読んで行った。
- Next: PR の merge の後に、手順 3 の新しい分岐を確かめる。
- Interventions:
  - by-design: PR 45 の片付けで、sandbox が止める main の更新を本人が実行した。
  - decision: 手順 3 の修正を指示した。

### 2026-12-15 — feat/43-todoist-silver

- Feature: todoist-silver
- Goal: Issue #43。`brz_todoist` の 7 table から dbt で `slv_todoist` の 13 の view を作り、silver 以降の時刻の型の規則を決める。
- What was done:
  - brainstorming で spec を書き、承認を得て plan を書き、Native で実装した。
  - 使い捨ての lake に Todoist の fixture も load するようにした (`tests/transformation/load_fixture_bronze.py`)。
  - dbt の session の `TimeZone` を `UTC` に固定し、日本時間の日付は macro `tokyo_date` で明示して変換するようにした。
  - 13 の model、全 column の description と primary key の test、11 の unit test、criterion 2 の pytest を足した。
  - `data-modeling.md` に「時刻と日付」の節を、`naming.md` に `_at` と `_local_datetime` を、`api/todoist.md` に `extra_data` の実測を、README.md に build の command を書いた。
  - branch 全体の review (opus) の Important 2 件を直した: Z のない時刻を macro `utc_timestamp` で失敗させる、`extra_data` の 35 の key をすべて unit test で確かめる。`ignore_days` の description も直した。
  - Todoist の model が増えて失敗した既存の test 2 件を、本人の了承を得て直した (schema の一覧に `slv_todoist` を足す、MoneyForward だけの lake での build を `silver.money_forward gold.finance` に絞る)。
- Verification:
  - 編集の前に worktree で `bash init.sh` → exit 0
  - 最終の code で `bash init.sh` → exit 0 (pytest 167 passed、dbt の unit test PASS=15、`ls tmp | grep -c lake` = 0)。1 回目は exit 1 だったが、実行中に agent がこの file と `feature_list.json` を書き換えたため dbt-yaml の hook が変更を拾ったもので、file に触れずに再実行して通った
  - `uv run --frozen pytest -q tests/transformation/test_todoist_silver_build.py` → 7 passed
  - Todoist の unit test を使い捨ての lake で実行 → PASS=11
  - `AT TIME ZONE` を外すと、日付の unit test と criterion 2.3 の pytest が失敗することを確かめ、戻した。
  - review の修正: `test_fails_to_read_an_activity_due_without_a_time_zone` が修正の前に失敗し (DID NOT RAISE)、修正の後に通った。
  - 既存の test 2 件: `pytest -k "naming_rules or past_months"` → 8 passed
  - 本人が実データの lake で `uv run dbt build --select silver.todoist --project-dir transformation --profiles-dir transformation` → Done. PASS=63 (view 13、data test 39、unit test 11)、ERROR=0 (完了基準 6)
- Commits: 2fe3411, 2dcf85c, e3ba85e, 9830cc3, 0ff2d95, 2a94dc0, 4a15856, 32852c1, および本 entry を含む commit
- Decisions:
  - 時刻は TIMESTAMPTZ のまま、日本時間の `_date` column を足す (A 案、本人が選択)。
  - JSON の column はすべて展開する (案 3、本人が選択)。
  - plan は Native で実行した。task が互いの成果に依存し、1 つの流れで進める方が安いため。
  - Task 2〜4 の commit をまとめた。dbt-yaml の hook が YAML のない model を拒むため。
  - `activities` の `name` と `content` は `from_json` の struct から取った。SQLFluff の RF04 を緩めないため。
  - `.pre-commit-config.yaml` は変えていない。dbt-yaml の hook は `tests/ingestion/todoist_helpers.py` を監視しないので、その file だけの変更は commit 時でなく init.sh で見つかる。
  - review の Minor のうち 3 件は見送った: `access_configuration` が JSON の null になりうる、整数の column で小数が丸められる (API の定義では整数)、連続達成の 4 種と task の deadline・所要時間と project の access に値の test がない。
  - `/ponytail-review` と `/security-review` は指摘なし。spec の builder check は subagent でなく self-check で行った。
- Issues:
  - full build に Todoist が加わり、`tests/transformation` の pytest が約 110 秒から約 310 秒に延びた。
  - `ignore_days` の曜日の番号の意味は、公式の説明が食い違っており確かめていない。
- Next: PR 47 の merge の後に `/cleaning-up-merged-branches` で片付ける。
- Interventions:
  - decision: 時刻の型を A 案にした。
  - decision: JSON を案 3 (すべて展開) にした。
  - by-design: 本人が実データの JSON の形だけを表示する script を実行し、結果を共有した。
  - decision: spec を承認した。
  - permission: 既存の test 2 件の変更で止まり、本人が了承した (shell での書き換えは止め、Edit tool で行った)。
  - by-design: 本人が実データの lake で `slv_todoist` を build した (完了基準 6)。

### 2026-12-15 — perf/48-faster-pytest

- Feature: faster-pytest
- Goal: Issue #48。init.sh の pytest を、並列化と dbt の build の範囲の絞り込みで速くする。
- What was done:
  - brainstorming で設計を決め、承認を得て spec と plan を書き、Native で実装した。
  - `load_fixture_bronze()` に `sources` を足した (既定は両方。未知の名前は `ValueError`)。test を 3 件足した (`test_load_fixture_bronze_sources.py`)。
  - MoneyForward silver と finance gold の build の test は MoneyForward だけを取り込み、`silver.money_forward` (finance は `gold.finance` も) だけを build するようにした。Todoist silver の test は Todoist だけを取り込むようにした。
  - `pytest-xdist` を dev group に足し、init.sh の step 5 を `pytest -n auto` にした。
- Verification:
  - 編集の前に worktree で `bash init.sh` → exit 0 (pytest 167 passed)
  - `uv run --frozen pytest tests/transformation -q` (直列) → 54 passed in 225s (Issue の計測では約 310 秒)
  - 計測 (同じ machine、各 step の時刻を記録する wrapper で init.sh を実行):

    | | init.sh 全体 | step 5 (pytest) |
    |---|---|---|
    | 変更前 (7f60c5f) | 466 秒 | 420 秒 (167 passed) |
    | 変更後 (6fdd20e) | 166 秒 | 120 秒 (170 passed) |

  - 変更後の init.sh で、skip と並列からの除外はない。dbt の unit test は PASS=15。
  - pytest の `rm_rf` の warning (sandbox が古い basetemp の `.dlt/secrets.toml` を消させない) は変更前にも同じ数あり、この変更とは関係ない。
- Commits: f69d295, 7392ee4, 3d11136, 081ca18, 6fdd20e, および本 entry を含む commit
- Decisions:
  - plan は Native で実行した。task が 4 つと少なく、interface も単純なため。
  - `-n auto` は `addopts` ではなく init.sh に書いた。1 件を直接実行するときは直列のままにするため。
  - spec の「test を 1 件足す」に対して、実装では 3 件 (指定した source だけ、既定で両方、未知の名前の拒否) を足した。
  - review (superpowers) の Minor のうち 2 件を見送った: Todoist の test の `--select` を定数にする (spec で「今のまま」とした)、`sources` に str を渡したときの error の文面 (test 用の helper で、呼び出し元が限られる)。
  - `/ponytail-review` と `/security-review` は指摘なし。
- Issues: 速さはまだ `test_dbt_project_build.py` の全体の build と dbt の parse に依る。build 済みの lake の共有は別に検討する (Issue #48 の対象外)。
- Next: PR の merge の後に `/cleaning-up-merged-branches` で片付ける。
- Interventions:
  - decision: 設計を承認した。

### 2026-12-16 — docs/sandbox-standalone-commands

- Feature: none (docs のみ)
- Goal: sandbox の例外 (`gh issue` など) が単独の command でしか効かないことを AGENTS.md に書き、同じ誤りを防ぐ。
- What was done:
  - Todoist の gold の設計を本人と話し、Issue #50 にまとめた (実装はしない)。
  - その途中で `grep ... ; (gh issue list)` が sandbox の中で動いて失敗し、agent は「この session から Issue を作れない」と誤って判断した。本人が手で `gh issue create` を実行した。単独の `gh issue view 50` と `gh issue edit 50` は動いた。`gh ... > file` も失敗した。
  - AGENTS.md の `.claude/settings.json` の行に、例外は単独の 1 行で実行することを足した。
- Verification:
  - `bash init.sh` → exit 0 (下の commit の前に実行)
  - `gh issue view 50 --repo soonraah/dozou --json number,title` → 単独では成功した
- Commits: 本 entry を含む commit
- Decisions:
  - agent の memory にも同じ注意を書いた。memory は Claude Code にしか効かないので、AGENTS.md にも書いた。
  - つないだ command を検出する hook は作らない。原因は知識の不足で、1 行の記述で足りるため。
- Issues: none
- Next: Issue #50 の spec を書く。
- Interventions:
  - decision: Todoist の gold の設計 (domain、model の形、`dim_task`、取り込み前の完了を入れない) を本人が決めた。
  - rework: agent が Issue を作れないと誤って判断し、本人が手で `gh issue create` を実行した。

### 2026-12-17 — feat/50-productivity-gold

- Feature: productivity-gold
- Goal: Issue #50。`slv_todoist` から `gld_productivity` の dim と fact を作り、完了の推移と未完了の推移を join 1 つで見られるようにする。
- What was done:
  - brainstorming で spec の未決事項を決め、承認を得て spec と plan を書き、Native で実装した。
  - `dim_task`、`dim_project`、`fct_task_completions`、`fct_open_task_snapshots` を table で作り、YAML (description、primary key と `relationships` の test) と unit test 7 件を足した。
  - `tests/transformation/test_productivity_gold_build.py` を足し、`test_dbt_project_build.py` の schema の期待値に `gld_productivity` を足した (spec で承認済み)。
  - `data-modeling.md` の domain の一覧と README.md の build の command を直した。
- Verification:
  - `bash init.sh` → exit 0 (pytest 176 passed、dbt の unit test PASS=22、`tmp/` に lake は残らない)
  - `pytest tests/transformation/test_productivity_gold_build.py tests/transformation/test_dbt_project_build.py -n auto` → 21 passed
  - mutation: 並びを文字列の `activity_id` にすると tie の unit test が FAIL、`completed_date + 1` を `+ 0` にすると dim_task の unit test が FAIL。どちらも戻した。
  - 本人が実データの lake で `uv run dbt build --select silver.todoist gold.productivity ...` → Done. PASS=87、ERROR=0 (完了基準 6)
- Commits: 6bba6ff, 626856a, 9aedabb, b286a09, 1466679, 20a08ae, 85bb8cf, 4710885, および本 entry を含む commit
- Decisions:
  - 完了の取り消しは案 B (直後に取り消された完了を除く) にした (本人が選択)。
  - `is_recurring` と `was_overdue` の key がない完了を false にした。`fct_open_task_snapshots` に対象日の列を足さなかった。`dim_task` にセクションの名前を持たせた。`parent_task_key` に `relationships` を付けなかった (spec に agent の判断として記載)。
  - plan は Native で実行した。task が 6 つで、key の式を共有し 1 つの流れで進める方が安いため。
  - unit test の期待値に md5 の値を書かない。betterleaks が generic-api-key として commit を止めるため。key の式は pytest の join の test で確かめる。
  - SQLFluff の RF04 (`name` の alias) は、silver と同じく struct を経由して避けた。
  - `dim_project` で NULL の `project_id` を除いた。
  - spec の builder check は subagent でなく self-check で行い、advisor の指摘 (dim の key の集め方、既存の test の変更の明記、取り消しの規則の明確化) を反映した。
  - review の Minor を見送った: `dim_task` の `NOT IN` (NULL の `task_id` は silver と bronze で防がれる)、`fct_task_completions.task_key` に `not_null` がない (spec の test の範囲の外)、操作ログの最新の行に名前がないと NULL になる (spec の文言どおり)、桁数の違う ID の test が fact だけ、Nit 2 件 (別名の冗長さ、md5 を macro にしない)。
  - `/ponytail-review` は Ship、`/security-review` は指摘なし。
- Issues:
  - 操作ログと `tasks` で ID の形が同じかは、test では確かめられない。違うと `dim_task` に `added_at` が NULL の重複した行ができる。
- Next: PR の merge の後に `/cleaning-up-merged-branches` で片付ける。
- Interventions:
  - decision: 取り消しの扱いを案 B にした。
  - decision: spec を承認した。
  - by-design: 本人が実データの lake で `gld_productivity` を build した (完了基準 6)。
