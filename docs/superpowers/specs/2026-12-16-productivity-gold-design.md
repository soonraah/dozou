# Todoist の gold の model の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-16) |
| 作成日 | 2026-12-16 |
| 規模 | project (1 branch) |
| feature | `productivity-gold` |
| Issue | <https://github.com/soonraah/dozou/issues/50> |
| 関連文書 | [todoist-silver の spec](2026-12-15-todoist-silver-design.md) / [finance-gold の spec](2026-12-07-finance-gold-design.md) / [todoist.md](../../references/api/todoist.md) / [data-modeling.md](../../references/data-modeling.md) / [naming.md](../../references/naming.md) |

## 目的

`slv_todoist` から、dbt で `gld_productivity` の dim と fact を作る。
タスクの「こなすペース」(完了の推移) と「溜め込み」(未完了の推移) を、dim と fact の join 1 つで見られるようにするためである (本人、Issue #50)。

## 目標、非目標、反目標

目標は次のとおりである。

- `gld_productivity` に `dim_task`、`dim_project`、`fct_task_completions`、`fct_open_task_snapshots` を table で作る。
- fact から辿れない task と project を作らない (`relationships` の test が通る)。
- `data-modeling.md` の domain の一覧に `productivity` を足す。

次のものは対象にしない (Issue #50)。

- `gld_common.dim_date`。曜日や祝日で見たくなった時点で作る。
- `dim_label`、`dim_section`、`dim_priority`、label の bridge。
- karma、目標の連続達成、`productivity_*` の統計。
- platinum の table と可視化。
- SCD type 2 (名前の変更の履歴)。
- 取り込みを始める前の完了 (`completed_tasks` にしかない、一度きりの完了)。完了は操作ログだけから数える ([todoist.md](../../references/api/todoist.md) の「完了数の数え方」)。

反目標は次のとおりである。

- 完了を二重に数える (操作ログと `completed_tasks` の両方から数える)。
- 取り消した完了を、完了として数える。
- 可視化の都合で silver の粒度や規則を変える。

## Approaches

### model の形

Issue #50 で本人が決めた (2026-12-16)。

- **A + `dim_task` (採用)**: finance と同じ最小の star schema に、`dim_task` を足す。label は fact の `VARCHAR[]` の列で持ち、分けるときは query で `unnest` する。
- 退けた形: label の bridge と `dim_label`。label の名前は fact の列で足り、bridge は join を 1 つ増やす。

### 完了の取り消し (`uncompleted`)

| 案 | 内容 | 利点と欠点 |
|---|---|---|
| A | 無視する | 最も単純。誤って完了して戻した分も数える |
| **B (採用)** | 取り消された完了を fact から除く | 数が実態に合い、fact の 1 行の意味 (完了 1 回) が変わらない。window 関数が 1 つ要る |
| C | 取り消しも fact に入れ、±1 の列で和を取る | 履歴が残るが、1 行の意味が「完了に関する出来事」に変わり、数えるたびに和が要る |

本人が B を選んだ (2026-12-16)。

## 設計

### file の置き場所

```text
transformation/models/gold/productivity/
  productivity__dim_task.sql
  productivity__dim_project.sql
  productivity__fct_task_completions.sql
  productivity__fct_open_task_snapshots.sql
  _productivity__models.yml        # 説明と data test
  _productivity__unit_tests.yml    # unit test
```

4 つの model は、gold の既定の materialization (table) のままにする。

### key

- `task_key` は `task_id`、`project_key` は `project_id` の hash にする (data-modeling.md の「surrogate key」)。式は builder に任せ、dim と fact で同じ式を使う。
- `priority_label` は `'P' || (5 - priority)` とする。API の `priority` 4 が画面の「P1」にあたる (todoist.md)。`priority` が NULL なら NULL にする。

### `gld_productivity.fct_task_completions`

1 行 = タスクの完了 1 回 (繰り返しの各回を含む)。取り消された完了は含めない。

| column | 型 | 内容 |
|---|---|---|
| `activity_id` | text (primary key) | 完了の出来事の ID (silver の `activity_id`) |
| `occurred_at` | timestamptz | 完了した時刻 |
| `occurred_date` | date | 完了した日本時間の日付 |
| `task_key` | text | `dim_task` への key |
| `project_key` | text | `dim_project` への key (`parent_project_id` の hash) |
| `is_recurring` | boolean | 繰り返しタスクの完了か |
| `is_overdue_at_completion` | boolean | 期限を過ぎてから完了したか |
| `labels` | text[] | 完了したときの label の名前 |
| `priority` | bigint | 完了したときの優先度 (API の値) |
| `priority_label` | text | 画面の表記 (`P1` から `P4`) |

- `slv_todoist.activities` の `object_type = 'item'` かつ `event_type = 'completed'` の行を使う。
- 取り消し (案 B) は次の規則で除く。
  - `object_type = 'item'` で `event_type` が `completed` か `uncompleted` の行を、`object_id` ごとに `occurred_at` の順に並べる。同じ時刻は `activity_id` を数値 (`HUGEINT`) にして順を決める。`activity_id` は 64 bit に収まらず、文字列の順は桁数が違うと崩れるためである。
  - 次の行が `uncompleted` である `completed` の行を除く。
  - 前に `completed` がない `uncompleted` (操作ログの最初の行より前の完了の取り消し) は、何もしない。
- 操作ログの `extra_data` に `is_recurring` や `was_overdue` の key がない行がある (todoist.md、fixture の `taskOnce`)。key がなければ false にする (私の判断)。key がないのは一度きりのタスクや期限のないタスクとみられ、NULL のままだと `where is_recurring` と `where not is_recurring` の両方から落ちるためである。
- `labels` と `priority` は操作ログの値のままにし、key がなければ NULL にする。完了したときの値を表すので、dim の最新の値で埋めない。

### `gld_productivity.fct_open_task_snapshots`

1 行 = ある取得の日の、未完了タスク 1 件 (periodic snapshot)。

| column | 型 | 内容 |
|---|---|---|
| `snapshot_date` | date | 取得した日 (silver のまま) |
| `task_key` | text | `dim_task` への key |
| `project_key` | text | `dim_project` への key |
| `due_date` | date | 期限の日付。期限がなければ NULL |
| `is_overdue` | boolean | `due_date < snapshot_date`。期限がなければ false |
| `num_postponements` | bigint | 期限の日付を変えた回数 |
| `labels` | text[] | label の名前 |
| `priority` | bigint | 優先度 (API の値) |
| `priority_label` | text | 画面の表記 (`P1` から `P4`) |

- primary key は (`snapshot_date`, `task_key`) である。
- `slv_todoist.tasks` のすべての行を使う (サブタスクを含む)。
- 取得は対象日 D の終わった後に行うので、`snapshot_date` は D + 1 で、取得した時点の状態を表す (todoist-ingest の spec)。期限が D 以前のタスクは、D の終わりに期限を過ぎているので、`due_date < snapshot_date` で期限切れになる。時刻のある期限も日付で比べる。
- 完了の推移 (`occurred_date`) と並べて描くときは、`snapshot_date - 1` が対象日にあたる。このことを model の description に書く。fact の値は silver の `snapshot_date` のまま持ち、列を足さない (私の判断)。

### `gld_productivity.dim_task`

1 行 = タスク 1 件。最新の値だけを持つ (SCD type 1)。

| column | 型 | 内容 |
|---|---|---|
| `task_key` | text (primary key) | `task_id` の hash |
| `task_id` | text | Todoist のタスクの ID |
| `content` | text | タスク名 |
| `due_string` | text | 期限の入力の表現 (`every day` など) |
| `added_at` | timestamptz | 作成した時刻 |
| `parent_task_key` | text | 親タスクの `task_key`。親がなければ NULL |
| `section_name` | text | セクションの名前 |

- 行の集合は、次の和集合にする。fact の 2 つは `activities` と `tasks` から作るので、fact から辿れない task は出ない。
  - `tasks` のすべての snapshot の `task_id`
  - `activities` の `object_type = 'item'` の行の `object_id`
  - `completed_tasks` の `task_id`
- 値は、task ごとに最も新しい観測から取る。`tasks` の観測の日は `snapshot_date`、`completed_tasks` の観測の日は `completed_date` の翌日 (同じ時点の snapshot の日) とし、同じ日なら `tasks` を優先する。完了後に `tasks` から消えた一度きりのタスクは、`completed_tasks` の値になる。
- `tasks` にも `completed_tasks` にもないタスクは、最新の `activities` の行の `content` だけを持ち、ほかの列は NULL にする。
- `parent_task_key` には `relationships` の test を付けない。親タスクはどの fact にも出ないことがあり、dim の行の集合に入らないためである。
- `section_name` は、`slv_todoist.sections` の、その `section_id` の最新の行の `name` にする。なければ NULL にする。`dim_section` を作らないので、名前を dim に持つ (私の判断)。

### `gld_productivity.dim_project`

1 行 = プロジェクト 1 件。最新の値だけを持つ (SCD type 1)。

| column | 型 | 内容 |
|---|---|---|
| `project_key` | text (primary key) | `project_id` の hash |
| `project_id` | text | Todoist のプロジェクトの ID |
| `name` | text | プロジェクト名 |

- 行の集合は、次の和集合にする。過去の snapshot にしかないプロジェクトや、snapshot にないプロジェクトも fact から辿れるようにするためである。
  - `projects` のすべての snapshot の `project_id`
  - `tasks` のすべての snapshot の `project_id`
  - `fct_task_completions` の元になる完了の行の `parent_project_id`
- `name` は、`projects` のそのプロジェクトの最新の行の値にする。`projects` になければ、`activities` の `object_type = 'project'` の最新の行の `name` にし、それもなければ NULL にする。

### test

#### dbt の data test

- 4 つの model の primary key に `unique` と `not_null` を付ける。`fct_open_task_snapshots` の組の一意性は、finance と同じ書き方 (`column_name` に連結の式) にする。
- 2 つの fact の `task_key` と `project_key` に、dim への `relationships` を付ける。

#### dbt の unit test

`_productivity__unit_tests.yml` に置き、既存の型 (`<model>__<振る舞い>`、inline の dict、要る列だけ) に従う。
少なくとも次を確かめる。

- `fct_task_completions`
  - 完了 → 取り消しの組を除き、取り消しの後の再完了を残す。完了 → 取り消し → 完了 → 取り消しでは何も残らない。
  - 前に完了のない取り消しを無視する。
  - 同じ時刻の完了と取り消しを、`activity_id` の数値の順で並べる (桁数の違う ID で、文字列の順と数値の順が違う case)。
  - `is_recurring` と `was_overdue` の key がない行が false になる。
  - `priority` 4 が `P1`、1 が `P4`、NULL が NULL になる。
- `fct_open_task_snapshots`: 期限が `snapshot_date` の前日なら期限切れ、当日なら期限切れでなく、期限がなければ false になる。
- `dim_task`
  - 古い snapshot にしかないタスク、完了後に `tasks` から消えたタスク、操作ログにしかないタスクが、それぞれ 1 行になる。
  - `completed_tasks` と `tasks` の両方にあるタスクが、新しい方の値になる。
- `dim_project`: `projects` の snapshot になく、完了の行にだけあるプロジェクトが 1 行になり、名前が操作ログから取れる。

#### pytest

`tests/transformation/test_productivity_gold_build.py` を足す。
fixture の bronze (Todoist だけ) を取り込んだ lake で `silver.todoist` と `gold.productivity` を build し、素の DuckDB で確かめる。
fixture は変えない。取り消しや snapshot にないプロジェクトは unit test で確かめる。

### 既存の test の変更 (本人の承認が要る)

`gld_productivity` の schema が増えるので、次を変える。
確かめていることは変えず、期待値だけを変える。
この変更は、この spec の承認で本人の承認とする。

- `tests/transformation/test_dbt_project_build.py` の 53 行目の schema の期待値に、`gld_productivity` を足す。

### docs の変更

- `data-modeling.md`: 「未確定のこと」の domain の一覧に `productivity` (Todoist) を足す。最終更新日を直す。
- README.md の dbt の節: 実データの lake で Todoist の gold を build する command を書く。
- AGENTS.md: top-level の directory は変わらないので、表は変えない。

### 実データの lake での実行

本人が、取り込みの後に次の command で silver と gold を build する。

```bash
uv run dbt build --select silver.todoist gold.productivity --project-dir transformation --profiles-dir transformation
```

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる。step 6 で、`gld_productivity` の model の unit test が PASS する。
2. pytest で、fixture の bronze から build した lake が次を満たす。
   1. `gld_productivity` に 4 つの model が BASE TABLE として作られ、column 名と型がこの spec の表と一致する。
   2. `fct_task_completions` の行が、silver の `activities` の `item` の `completed` の行と、`activity_id` で一致する (fixture に取り消しはない)。
   3. `fct_open_task_snapshots` の行数が、silver の `tasks` の行数と一致する。
   4. 完了後に `tasks` から消えた fixture のタスク (`taskOnce`) が `dim_task` にあり、2 つの fact のすべての行が 2 つの dim と join できる。
   5. 2 回 build しても、gold の行と値が変わらない。
   6. primary key の `unique` と `not_null`、`relationships` の data test が実行され、pass する。
3. 上の「dbt の unit test」の各項目が、unit test で確かめられている。
4. 既存の `tests/transformation/test_dbt_project_build.py` の test が、上の「既存の test の変更」の範囲の変更だけで pass する。
5. `data-modeling.md` と README.md が、上の「docs の変更」のとおりに直っている。pymarkdown が pass する。
6. 本人が実データの lake で上の command を実行し、すべての test が通る (人間が確認)。

## agent が決めたこと

- 操作ログに `is_recurring` や `was_overdue` の key がない完了を false にすること。
- `fct_open_task_snapshots` に、対象日 (`snapshot_date - 1`) の列を足さないこと。
- `dim_task` にセクションの ID でなく名前を持つこと。
- `parent_task_key` に `relationships` の test を付けないこと。
- fixture を変えず、取り消しなどの場合を unit test で確かめること。

## builder に任せること

- hash の式と、macro にするか。
- model の SQL の書き方 (CTE の分け方、column の並び)。
- unit test の具体的な行と名前。
- pytest の test の名前と helper。
- description の文面。
