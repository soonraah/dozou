# Todoist の gold の model の実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `slv_todoist` から `gld_productivity` の `dim_task`、`dim_project`、`fct_task_completions`、`fct_open_task_snapshots` を table で作る。

**Architecture:** `transformation/models/gold/productivity/` に 4 つの SQL model と、説明と data test の YAML、unit test の YAML を置く。key は silver の ID の `md5`。fixture の bronze から build する pytest を 1 file 足す。

**Tech Stack:** dbt-duckdb、DuckLake、pytest。

**Spec:** `docs/superpowers/specs/2026-12-16-productivity-gold-design.md`

## Global Constraints

- column 名、型、行の規則は spec の表と節のとおりにする。
- dbt の command は `uv run dbt ... --project-dir transformation --profiles-dir transformation` とし、実行の前に `DOZOU_LAKE_DIR` を `tmp/` か scratchpad の下に向ける。
- YAML の column と `data_type` は dbt-osmosis で写す (README.md の「YAML」)。description は日本語の常体、識別子は `` ` `` で囲み、1 行に書く。
- pytest は `.claude/rules/pytest.md` に従う。spec の完了基準を確かめる test には `@pytest.mark.criterion("productivity-gold", "<番号>")` を付ける。
- 既存の test で変えてよいのは、`tests/transformation/test_dbt_project_build.py` の schema の期待値に `gld_productivity` を足すことだけである。

## Review Focus

- `activity_id` の桁数が違う同時刻の完了と取り消し: 数値の順で並べる (Task 2 の unit test)。
- 完了 → 取り消し → 完了 → 取り消し: 何も残らない (Task 2)。
- 前に完了がない取り消し: 無視する (Task 2)。
- 完了後に `tasks` から消えたタスクと、古い snapshot にしかないプロジェクト: dim に残り、`relationships` が通る (Task 3、Task 4)。
- `extra_data` に `is_recurring` や `was_overdue` がない完了: false になる (Task 2)。

---

### Task 1: `fct_open_task_snapshots`

**Files:**

- Create: `transformation/models/gold/productivity/productivity__fct_open_task_snapshots.sql`
- Create: `transformation/models/gold/productivity/_productivity__models.yml`
- Create: `transformation/models/gold/productivity/_productivity__unit_tests.yml`

**Interfaces:**

- Produces: `task_key = md5(task_id)`、`project_key = md5(project_id)`、`priority_label = 'P' || (5 - priority)`。Task 2〜4 もこの式を使う。

- [ ] **Step 1: unit test `productivity__fct_open_task_snapshots__flags_tasks_due_before_the_snapshot_date` を書く**: `snapshot_date: 2026-03-11` で、`due_date` が `2026-03-10` (true)、`2026-03-11` (false)、NULL (false) の 3 行。`priority` 4 → `P1`、1 → `P4`。
- [ ] **Step 2: SQL を書く**: `ref('todoist__tasks')` のすべての行。`is_overdue = coalesce(due_date < snapshot_date, false)`。
- [ ] **Step 3: YAML を書く**: dbt-osmosis で column を写し、description を書く。model の description に「`snapshot_date` は対象日の翌日で、取得した時点の状態。完了の `occurred_date` と並べるときは `snapshot_date - 1` が対象日」と書く。組の `unique` (`snapshot_date || '|' || task_key`) と、両方の `not_null` を付ける。`relationships` は Task 3、4 で足す。
- [ ] **Step 4: unit test を実行する**: `uv run dbt test --select test_type:unit,productivity__fct_open_task_snapshots ...` → PASS。
- [ ] **Step 5: commit する** (`feat: add the open task snapshots fact`)

### Task 2: `fct_task_completions`

**Files:**

- Create: `transformation/models/gold/productivity/productivity__fct_task_completions.sql`
- Modify: `_productivity__models.yml`、`_productivity__unit_tests.yml`

- [ ] **Step 1: unit test を書く** (input は `ref('todoist__activities')`)
  - `__drops_completions_undone_right_after`: task A の完了 (c1) → 取り消し → 完了 (c3)。task B の完了 → 取り消し → 完了 → 取り消し。task C の取り消しだけ。期待は c3 の 1 行。
  - `__orders_ties_by_the_numeric_activity_id`: 同じ `occurred_at` に、完了 `activity_id: "9"` と取り消し `"10"`。数値では完了が先なので、完了は除かれる (文字列の順では残る)。
  - `__treats_missing_flags_as_false`: `is_recurring` と `is_overdue_at_completion` が NULL の完了 → false。`priority` 4 → `P1`、NULL → NULL。
  - `item` 以外 (`project` の `completed`) と、`updated` の行が入らないことも、最初の test の given に含める。
- [ ] **Step 2: SQL を書く**: `object_type = 'item'` かつ `event_type in ('completed', 'uncompleted')` の行に、`lead(event_type) over (partition by object_id order by occurred_at, activity_id::hugeint)` を付ける。`event_type = 'completed'` で、`lead` が `'uncompleted'` でない行を残す。`project_key = md5(parent_project_id)`。
- [ ] **Step 3: YAML を書く**: `activity_id` に `unique` と `not_null`。
- [ ] **Step 4: unit test を実行する** → PASS。
- [ ] **Step 5: commit する** (`feat: add the task completions fact`)

### Task 3: `dim_task`

**Files:**

- Create: `transformation/models/gold/productivity/productivity__dim_task.sql`
- Modify: `_productivity__models.yml`、`_productivity__unit_tests.yml`

- [ ] **Step 1: unit test を書く** (input は `todoist__tasks`、`todoist__completed_tasks`、`todoist__activities`、`todoist__sections`)
  - `__lists_tasks_from_every_source`: 古い snapshot にしかないタスク、`completed_tasks` にしかないタスク、操作ログにしかないタスク (`content` だけで、ほかは NULL) が 1 行ずつになる。
  - `__keeps_the_latest_observation`: task X は snapshot `2026-03-11` と、`completed_date: 2026-03-11` の completed_tasks (観測の日 `2026-03-12`) にある → completed_tasks の値。task Y は snapshot `2026-03-12` と、`completed_date: 2026-03-11` → 同じ日なので tasks の値。`section_name` は最新の sections の行の `name`。`parent_task_key = md5(parent_id)`。
- [ ] **Step 2: SQL を書く**: tasks (観測の日 = `snapshot_date`、優先 1) と completed_tasks (観測の日 = `completed_date + 1`、優先 2) を union し、`task_id` ごとに `row_number() over (order by 観測の日 desc, 優先)` の先頭を取る。それにない `item` の操作ログの `object_id` を、最新の `content` で足す。
- [ ] **Step 3: YAML を書く**: `task_key` に `unique` と `not_null`。2 つの fact の `task_key` に `relationships` (`to: ref('productivity__dim_task')`、`field: task_key`) を足す。
- [ ] **Step 4: unit test を実行する** → PASS。
- [ ] **Step 5: commit する** (`feat: add the task dimension`)

### Task 4: `dim_project`

**Files:**

- Create: `transformation/models/gold/productivity/productivity__dim_project.sql`
- Modify: `_productivity__models.yml`、`_productivity__unit_tests.yml`

- [ ] **Step 1: unit test `productivity__dim_project__lists_projects_seen_anywhere` を書く**: 古い snapshot にしかないプロジェクト (最新の名前)、tasks にだけあるプロジェクト (名前 NULL)、`item:completed` の `parent_project_id` にだけあり、`object_type = 'project'` の操作ログに `name` があるプロジェクト (その名前)。
- [ ] **Step 2: SQL を書く**: key の集合は、`todoist__projects` と `todoist__tasks` の全行の ID、`item` の `completed` の `parent_project_id`。`name` は projects の最新の行、なければ `project` の操作ログの最新の `name`。
- [ ] **Step 3: YAML を書く**: `project_key` に `unique` と `not_null`。2 つの fact の `project_key` に `relationships` を足す。
- [ ] **Step 4: unit test を実行する** → PASS。
- [ ] **Step 5: commit する** (`feat: add the project dimension`)

### Task 5: pytest と既存の test

**Files:**

- Create: `tests/transformation/test_productivity_gold_build.py`
- Modify: `tests/transformation/test_dbt_project_build.py` (53 行目)

fixture を取り込み (`load_fixture_bronze(dbt_env.lake_dir, tmp_path, ("todoist",))`)、`dbt build --select silver.todoist gold.productivity` を実行する。class は `TestProductivityGold`。

- [ ] **Step 1: test を書く**
  - `test_writes_the_four_models_as_tables` (2.1): 4 つが BASE TABLE で、column と型が spec の表のとおり。
  - `test_keeps_every_completion_of_silver` (2.2): `activity_id` の集合が silver の `item` の `completed` の行と一致し、2 件。
  - `test_keeps_every_open_task_of_silver` (2.3): 行数が silver の `tasks` と一致する。
  - `test_joins_every_fact_row_to_the_dimensions` (2.4): `dim_task` に `md5('taskOnce')` があり、2 つの fact を 2 つの dim と inner join した行数が fact の行数と一致する。
  - `test_leaves_gold_unchanged_when_built_twice` (2.5)。
  - `test_runs_the_key_tests` (2.6): build の結果に、4 つの primary key の test と 4 つの `relationships` の test があり、すべて pass。
- [ ] **Step 2: 53 行目の期待値を `["gld_finance", "gld_productivity", "main", "slv_money_forward", "slv_todoist"]` にする** (spec で承認済み)。
- [ ] **Step 3: 実行する**: `uv run --frozen pytest tests/transformation/test_productivity_gold_build.py tests/transformation/test_dbt_project_build.py -n auto` → すべて pass。
- [ ] **Step 4: commit する** (`test: build the productivity gold from the fixture`)

### Task 6: docs と仕上げ

- [ ] `data-modeling.md` の「未確定のこと」の domain の一覧に `productivity` (Todoist) を足し、最終更新日を 2026-12-16 にする。
- [ ] README.md の dbt の節に、`uv run dbt build --select silver.todoist gold.productivity --project-dir transformation --profiles-dir transformation` を足す。
- [ ] `bash init.sh` → exit 0。
- [ ] commit する (`docs: describe the productivity gold`)。その後、branch 全体の review (superpowers、`/ponytail-review`、`/security-review`) を行う。
