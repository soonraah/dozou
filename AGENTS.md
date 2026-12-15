# AGENTS.md

dozou (個人の data platform) で作業する agent への入口である。
`CLAUDE.md`、`.claude/CLAUDE.md`、`CLAUDE.local.md` は作らない。
どれか 1 つでもあると、Claude Code はこの `AGENTS.md` を読まなくなる。

## 起動手順

1. `bash init.sh` を実行する。失敗したら、新しい作業の前に原因を直す。
   cache や git hooks の設定が原因で失敗したときは、cache の env を上書きして回避せず、作業を止めて人間に依頼する。これは Interventions に `permission` として記録する。
2. `claude-progress.md` の最新の session を読み、前回の続きを把握する。
3. `git log --oneline -5` を実行し、progress の記録と実際の commit がずれていないかを確かめる。
4. `feature_list.json` を読み、扱う feature を 1 つ決める。

## プロジェクト構成

| path | 役割 |
|---|---|
| `AGENTS.md` | agent への入口。この file |
| `init.sh` | 環境の準備と検証。session の最初に実行する |
| `claude-progress.md` | session ごとの作業ログと介入の記録 |
| `feature_list.json` | feature ごとの状態と、完了を示す証拠 |
| `docs/strategies/` | 戦略ドキュメント。方針や判断の背景を探すときに読む |
| `docs/references/` | 作業で従う基準の文書 (`data-modeling.md`: データモデリングの方針、`data-pipeline.md`: 冪等性などパイプラインの実行の方針、`naming.md`: schema、table、column の命名)。`api/` には取り込み元の API の調査結果を置く |
| `docs/superpowers/specs/` | feature ごとの設計 (spec)。完了基準はここに書く |
| `docs/superpowers/plans/` | spec を実装する計画 |
| `pyproject.toml` / `uv.lock` | Python の依存関係。uv で管理する。dbt-osmosis は `yaml` group にあり、`.venv-yaml` で動く (README.md の SQLFluff) |
| `.tool-versions` | asdf で固定する CLI の version (uv、ponytail の hook が使う node など) |
| `.pre-commit-config.yaml` | commit 時の check (Conventional Commits、betterleaks による secret の scan、`tests/fixtures/` の外の CSV の拒否、black、flake8、pymarkdown、SQLFluff) |
| `.github/` | PR template |
| `.claude/settings.json` | Claude Code の project 設定 (sandbox: 必須で、外での再実行は禁止。例外は `git fetch origin`、`git push`、`git push -u origin HEAD`、`gh pr`、`gh issue`。例外は command が単独のときだけ効き、`;`、`&&`、`|`、`>`、`( )` でつなぐと sandbox の中で動いて失敗するので、単独の 1 行で実行する。認証情報と実データの読み取りと、sandbox を通らない tool の deny。plugin の `security-guidance@claude-plugins-official`: 編集と差分の security の警告、`dbt@dbt-agent-marketplace`: dbt の agent skills、`superpowers@claude-plugins-official`: spec → plan → 実装の flow、`ponytail@ponytail`: 実装を最小にする常駐の mode と `/ponytail-review` など。marketplace は自動更新) |
| `.claude/claude-security-guidance.md` | security-guidance の review に渡す dozou の rule。prompt に入るので機密を書かない |
| `.claude/rules/` | Claude Code が session の起動時に読む rules (`pytest.md`: pytest の test の書き方) |
| `.claude/skills/` | project の skill (`cleaning-up-merged-branches`: PR の merge の後に、本人が session を archive する前に `/cleaning-up-merged-branches` で呼び、worktree と local branch を片付ける) |
| `.mcp.json` | project の MCP server (`dlt`: dlt-mcp) の登録 |
| `.dlt/` | dlt の設定。`secrets.toml` は commit せず、読まない |
| `ingestion/` | dlt の pipeline。外部のデータを bronze に取り込む。実データでの実行は人間が行う (README.md) |
| `transformation/` | dbt project。bronze から silver 以降の層を作る。lake は `DOZOU_LAKE_DIR` で選び、agent は必ず `tmp/` か scratchpad の下に向ける。実データの lake での実行は人間が行う (README.md) |
| `tests/` | pytest の test。source の階層を写して置く (`tests/ingestion/`、`tests/transformation/`)。架空の値の fixture は `tests/fixtures/` |

top-level の directory を追加・変更したら、この表も更新する。

## 作業の進め方

- 1 session で扱う feature は 1 つにする。
- 選んだ feature の範囲の外は変えない。blocker を外すための最小限の修正だけは許す。
- repo の file の変更は、文書や設定だけの変更も含めて、すべて git worktree の上で行う。最初の編集の前に worktree に入り、作れないときは main の checkout で進めず、人間に依頼する。worktree に入ったら、その中で `bash init.sh` を実行する (`.venv` は worktree ごとに作られる)。
- git hooks は main の checkout の `.venv` を使うので、main の `.venv` は消さない。
- branch 名は `<type>/<slug>` とする。`<type>` は Conventional Commits の type (`feat`、`fix`、`docs`、`chore` など)、`<slug>` は kebab-case で、feature の作業では `feature_list.json` の `id` にする。GitHub Issue の作業では `<type>/<issue_no>-<slug>` とする (例: `feat/19-finance-gold`)。
- test、pre-commit の check、spec の完了基準を、人間に断らずに削除・緩和・変更しない。
- 設計と計画は superpowers の flow (spec → plan → 実装) に従う。
- spec が承認されたら、plan の review や承認を人間に求めず、plan を commit してそのまま実装に進む。superpowers の `writing-plans` は plan の review を待つよう指示しているが、この規則を優先する。spec の範囲や完了基準を変える必要が出たときは、止めて人間に確認する。
- plan の実行方法 (Native か Subagent-driven か) は人間に尋ねず、agent が推奨する方で進める。選んだ方と理由は `claude-progress.md` の Decisions に書く。
- spec は人間が承認する。承認された spec の完了基準が、その feature の完了の定義になる。
- spec を承認したら、`feature_list.json` に feature を追加するか、既存の entry に `spec` の path を書き、`status` を `in-progress` にする。
- dlt の docs は、まず `dlt` MCP server の `search_docs` で引く。index は dlt 1.18.1 のものなので、見つからないときや API の細部は <https://dlthub.com/docs/llms.txt> から該当ページを読む。
- dbt project (`transformation/`) の作業では、plugin `dbt` の次の skill を Skill tool で読んでから始める。skill が一覧にないときは plugin が install されていないので、人間に install を依頼する。
  - `dbt:using-dbt-for-analytics-engineering`: model の設計、追加、変更、data test、error の調査。
  - `dbt:adding-dbt-unit-test`: unit test の追加、変更。
  - `dbt:running-dbt-commands`: dbt の command の実行。
  - `dbt:fetching-dbt-docs`: dbt の docs を引くとき。
- dbt の skill とこの repo の文書 (`AGENTS.md`、`README.md`、`docs/references/`) が食い違うときは、repo の文書に従う。特に次の点に注意する。
  - skill の例の `dbt ...` は、`uv run dbt ... --project-dir transformation --profiles-dir transformation` と読み替える。`dbt show` を含め、実行の前に必ず `DOZOU_LAKE_DIR` を `tmp/` か scratchpad の下に向ける。未設定だと実データの lake につながる。
  - unit test の置き場所、名前、書式は README.md の「unit test」に、YAML の column と description は README.md の「YAML」と `docs/references/data-modeling.md` に従う。
  - column の改名や削除のために model の version を作らない (`dbt:working-with-dbt-mesh` は使わない)。下流の model を同じ変更の中で直す。
- superpowers の flow で branch 全体の review をするときは、同じ時点で `/ponytail-review` も branch を対象に実行する。superpowers の review は置き換えない。指摘は次のように扱う。
  - Must fix は直す。
  - Should fix は直すか見送るかを判断し、見送るときは理由を `claude-progress.md` に書く。
  - Nice to have は `claude-progress.md` に記録する。
  - 指摘を直すときも、この節の他の規則 (test、pre-commit の check、完了基準を人間に断らずに変えない) を優先する。
- branch 全体の review をするときは、`/security-review` も branch を対象に実行する。Critical と High の指摘は直す。それ以外は直すか、見送る理由を `claude-progress.md` に書く。

## Definition of Done

次をすべて満たしたときだけ、完了とする。

- `bash init.sh` が exit 0 で終わる。
- spec に書いた完了基準を満たし、それを示す証拠 (実行した command と結果) がある。
- `feature_list.json` の該当 feature に `evidence` と `testedAt` を書き、`status` を `pass` にしている。
- top-level の directory を追加・変更した場合は、プロジェクト構成の表を更新している。

## 終了手順

1. `claude-progress.md` に、書式に従って session の entry を追記する。人間の介入は Interventions に漏れなく書く。
2. 作業ツリーを clean state にして commit する。
3. feature の作業は main ではなく branch で行い、完了したら push して PR を作成する。

## feature list の規則

- `status` は `not-started`、`in-progress`、`pass`、`fail` のいずれかにする。
- 詰まったら `status` を `fail` にし、`evidence` に理由を書く。
- 未完了を隠すために feature を削除したり、`status` や `evidence` を書き換えたりしない。
- `pass` にできるのは、Definition of Done を満たしたときだけである。
