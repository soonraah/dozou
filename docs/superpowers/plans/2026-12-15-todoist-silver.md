# Todoist silver model Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `brz_todoist` の 7 つの table から、`slv_todoist` の 13 の view を dbt で作る。

**Architecture:** 使い捨ての lake に Todoist の fixture を load できるようにし、その上に source と model を足す。繰り返す式は 2 つの macro (日本時間の日付、タスクの column) にまとめる。

**Tech Stack:** dbt 1.12、dbt-duckdb、DuckDB 1.5.6、DuckLake、dbt-osmosis、pytest

**Spec:** [2026-12-15-todoist-silver-design.md](../specs/2026-12-15-todoist-silver-design.md)

## Global Constraints

- column 名と型は spec の「column」の節に従う。
- 日付への変換は `AT TIME ZONE 'Asia/Tokyo'` を明示する。`try_cast` は使わない。
- dbt は必ず `DOZOU_LAKE_DIR` を `tmp/` か scratchpad の下に向けて実行する。
- `ingestion/` と bronze の table は変えない。
- fixture と test の値はすべて架空とする。
- description は日本語の常体で、model とすべての column に書く。

## Review Focus

- 統計の配列が空 (`[]`) の日: その日の行が出ないだけで、build は成功する。→ Task 3 の unit test
- 連続達成の `start`、`end` が `null`: `NULL` になる。→ Task 3 の unit test
- 同じ取得の中で、後の取得が対象日を含まない: 前の取得の行が最新のまま残る。→ Task 3 の unit test
- `due` に timezone があり、日本時間で日付が変わる: 日本時間の日付になる。→ Task 2 の unit test
- `extra_data` が `null` の操作ログ: 行は残り、展開した column は `NULL` になる。→ Task 2 の unit test

## Task 1: 使い捨ての lake と dbt の設定

**Files:**

- Modify: `tests/transformation/load_fixture_bronze.py`、`transformation/profiles.yml`、`transformation/dbt_project.yml`
- Create: `transformation/models/bronze/todoist/_todoist__sources.yml`
- Test: `tests/transformation/test_load_fixture_bronze_script.py`

**Interfaces:**

- Produces: `load_fixture_bronze(lake_dir: Path, work_dir: Path) -> None` が `brz_todoist` も作る。raw file は `work_dir / "raw"` に置く。dbt の source 名は `todoist`。

- [ ] 既存の script の test に、`brz_todoist` の 7 つの table があることの assert を足し、失敗を確かめる。
- [ ] `write_raw` で `DAY` の events と `NEXT_DAY` の snapshots を書き、`ingestion.todoist.load` を呼ぶ。test が通ることを確かめる。
- [ ] profile に `settings: {TimeZone: UTC}` を、`dbt-osmosis` の `sources` に `todoist: "bronze/todoist/_todoist__sources.yml"` を足す。
- [ ] source の YAML に 7 つの table と description を書き、column は `dbt_yaml.sh apply` で入れる。
- [ ] commit する。

## Task 2: entity の 6 model

**Files:**

- Create: `transformation/macros/tokyo_date.sql`、`transformation/macros/todoist_task_columns.sql`
- Create: `transformation/models/silver/todoist/todoist__{activities,completed_tasks,tasks,projects,sections,labels}.sql`
- Create: `transformation/models/silver/todoist/_todoist__unit_tests.yml`

**Interfaces:**

- Produces: `tokyo_date(expression)` は `TIMESTAMPTZ` の式を日本時間の `DATE` にする。`todoist_task_columns()` は `tasks` と `completed_tasks` に共通の select の列を返す。

- [ ] 次の unit test を先に書き、model がないので失敗することを確かめる。

| unit test (`todoist__` を省く) | 入力 → 期待値 |
|---|---|
| `activities__dates_events_in_tokyo` | `2026-03-09 15:30+00` → `occurred_date` 2026-03-10、`2026-03-09 14:30+00` → 2026-03-09 |
| `activities__expands_extra_data` | key のある行は値、`{}` と `null` の行は `NULL`。`2026-03-10T14:59:59.000000Z` の期限 → `due_date` 2026-03-10 |
| `completed_tasks__dates_completions_in_tokyo` | `2026-03-09 15:30+00` → `completed_date` 2026-03-10 |
| `tasks__splits_the_due_by_its_format` | 終日、floating、`2026-03-12T16:00:00.000000Z` + `Europe/Madrid` (→ `due_date` 2026-03-13)、期限なし |

- [ ] macro と model を書き、unit test が通ることを確かめる。
- [ ] `tokyo_date` から `AT TIME ZONE` を一時的に外し、日付の test が失敗することを確かめて戻す (完了基準 4)。
- [ ] commit する。

## Task 3: 統計の 7 model

**Files:**

- Create: `transformation/models/silver/todoist/todoist__productivity_{stats,daily_completions,daily_project_completions,weekly_completions,weekly_project_completions,karma_days,karma_updates}.sql`
- Modify: `transformation/models/silver/todoist/_todoist__unit_tests.yml`

- [ ] 次の unit test を先に書き、失敗を確かめる。

| unit test (`todoist__productivity_` を省く) | 確かめること |
|---|---|
| `daily_completions__marks_the_latest_snapshot_of_each_day` | 2 回の取得で重なる日は後だけ true。後の取得にない日は前の行が true。内訳が空の日の合計も残る。配列が空の取得は行を出さない |
| `daily_project_completions__marks_the_latest_snapshot_of_each_day` | 後の取得の内訳から消えたプロジェクトの古い行は false |
| `weekly_completions__marks_the_latest_snapshot_of_each_week` | 重なる週は後だけ true |
| `weekly_project_completions__marks_the_latest_snapshot_of_each_week` | 消えたプロジェクトの古い行は false |
| `karma_days__marks_the_latest_snapshot_of_each_day` | 重なる日は後だけ true |
| `stats__expands_the_goals` | 目標、真偽値、連続達成。`start` と `end` の `null` は `NULL` |

- [ ] model を書き、unit test が通ることを確かめる。プロジェクト別の model は、日 (週) の行で `is_latest_snapshot` を決めてから内訳を展開する。
- [ ] commit する。

## Task 4: YAML と pytest

**Files:**

- Create: `transformation/models/silver/todoist/_todoist__models.yml`、`tests/transformation/test_todoist_silver_build.py`

- [ ] 13 の model の YAML に description と primary key の test を書き、`dbt_yaml.sh apply` の後に `check` が通ることを確かめる。
- [ ] pytest を `criterion("todoist-silver", ...)` 付きで書く: 2.1 view と column と型、2.2 行数、2.3 `UTC` と `Asia/Tokyo` の session で `DATE` の値が同じ、2.4 2 回 build、2.5 primary key の test。
- [ ] `uv run --frozen pytest tests/transformation` が通ることを確かめ、commit する。

## Task 5: 文書

**Files:**

- Modify: `docs/references/data-modeling.md`、`docs/references/naming.md`、`docs/references/api/todoist.md`、`README.md`

- [ ] spec の「文書」の節のとおりに直し、pymarkdown が通ることを確かめて commit する。

## Task 6: 検証と review

- [ ] `bash init.sh` が exit 0 で終わることを確かめる。
- [ ] branch 全体の review、`/ponytail-review`、`/security-review` を行い、指摘を扱う。
- [ ] `claude-progress.md` と `feature_list.json` を書き、push して PR を作る。完了基準 6 は本人が確かめるので、それまで `status` は `in-progress` のままにする。
