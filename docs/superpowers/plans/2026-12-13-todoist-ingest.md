# Todoist のデータを bronze に取り込む Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Todoist の API のデータを、対象日を指定して raw file に保存し、local の DuckLake (`dozou.brz_todoist`) に冪等に load する。

**Architecture:** `ingestion/todoist.py` に、対象日の解釈、fetch (API → raw file)、load (raw file → 検証 → dlt) を置く。load は検証と変換をすべて終えてから dlt を動かす。dlt の作業 directory は run ごとに一時 directory を作り、前の失敗を次の run に持ち越さない。

**Tech Stack:** Python 3.12、dlt 1.32.0 (`rest_client`、`ducklake`)、DuckDB、pytest

**Spec:** [docs/superpowers/specs/2026-12-13-todoist-ingest-design.md](../specs/2026-12-13-todoist-ingest-design.md)

**実行方法:** Native。1 つの module を順に育てる 4 つの task で、互いの関数に強く依存し、分けて渡す利点が小さいためである。

## Global Constraints

- agent は実際の API を呼ばず、token、`~/.local/share/dozou/`、`.dlt/secrets.toml` を読まない。
- token は環境変数 `TODOIST_API_TOKEN` だけから読み、repo、log、error の message、raw file に出さない。
- 対象日と `snapshot_date` の timezone は、code の定数 `Asia/Tokyo` にする。
- dlt の書き込みは `merge` の `delete-insert` だけにする。`append` と SCD type 2 は使わない。
- error の message と警告に、タスク名などの値を入れない。入れるのは file 名、table、行の番号、列名である。
- 依存は足さない。`ingestion/money_forward.py` は変えず、`lake_destination` と `default_lake_dir` を import する。
- test は `.claude/rules/pytest.md` に従う。書き込みは `tmp_path` の下だけにし、fixture は架空の値にする。mock は HTTP だけにする。
- 完了基準に対応する test には `@pytest.mark.criterion("todoist-ingest", "<番号>")` を付ける。下の表の「基準」の列がその番号である。
- commit message は Conventional Commits にし、末尾に `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` を付ける。

## 事前に確かめたこと (2026-12-13、dlt 1.32.0)

- run ごとに新しい `pipelines_dir` を使っても、`merge` は既存の行を正しく入れ替える。load の途中で失敗させた後の run は、新しく渡した行を load した。
- 行が 0 件の resource は table を作らず、失敗もしない。
- `json` の hint を付けた列は子の table に分かれず、`JSON` になる。`timestamp` は `TIMESTAMP WITH TIME ZONE` になり、値がすべて `null` の列も作られる。
- `RESTClient.paginate` は 4xx で `HTTPError` を出す。429 と 5xx は待って再試行するので、失敗の test には 400 番台を使う。
- `JSONResponseCursorPaginator(cursor_path="next_cursor", cursor_param="cursor")` は、`next_cursor` が `null` でも、key がなくても止まる。

## Review Focus

- 7 日の境: 対象日の 0 時が取得時刻のちょうど 7 日前なら request し、それより古ければ request しない。(Task 2)
- text の列に整数の ID が来る: 文字列にして load する。(Task 3)
- 日時に `Z` 以外の offset が付く、または timezone がない: 前者は同じ時刻として読み、後者は失敗させる。(Task 3)
- 強制終了で一時 file が残る: load は `*.json` だけを読み、無視する。(Task 3)
- 操作も完了もなかった日: 失敗せず、ほかの日の行も変わらない。(Task 4)

## File Structure

| file | 役割 |
|---|---|
| `ingestion/todoist.py` | pipeline のすべて |
| `tests/fixtures/todoist/responses.json` | 架空の応答。raw の key ごとに、ページの配列を持つ |
| `tests/ingestion/todoist_helpers.py` | 定数、応答の読み込み、raw file を書く helper |
| `tests/ingestion/conftest.py` | HTTP の代わりをする fixture `todoist_api` を足す |
| `tests/ingestion/test_todoist_args.py` | 対象日の指定 |
| `tests/ingestion/test_todoist_fetch.py` | fetch |
| `tests/ingestion/test_todoist_parse.py` | raw file の検証と変換 |
| `tests/ingestion/test_todoist_pipeline.py` | load と `main` |
| `README.md`、`docs/references/api/todoist.md` | 手順と取り込み方 |

---

### Task 1: 対象日の指定

**Files:**

- Create: `ingestion/todoist.py`
- Test: `tests/ingestion/test_todoist_args.py`

**Interfaces:**

- Produces:
  - `TIMEZONE = ZoneInfo("Asia/Tokyo")`
  - `parse_args(argv: list[str], today: dt.date) -> tuple[str, list[dt.date]]`。1 つ目は `"run"`、`"fetch"`、`"load"` のいずれか、2 つ目は古い順の対象日。誤りは argparse の `parser.error` (exit code 2) にする。
  - `day_window(day: dt.date) -> tuple[dt.datetime, dt.datetime]`。`TIMEZONE` の 0 時から翌日の 0 時まで。
  - `format_days(days: Iterable[dt.date]) -> str`。連続する日を `2026-01-01..2026-01-03` にまとめ、`,` でつなぐ。

- [ ] **Step 1: test を書く**

`today = dt.date(2026, 3, 11)` とする。

| class と test | 確かめること | 基準 |
|---|---|---|
| `TestParseArgs::test_defaults_to_running_yesterday` | `[]` → `("run", [2026-03-10])` | 2.4 |
| `TestParseArgs::test_selects_the_requested_days` (parametrize) | `["fetch", "--date", "2026-03-01"]` → その 1 日。`["load", "--from", "2026-02-27", "--to", "2026-03-01"]` → 2/27、2/28、3/1 | 2.4 |
| `TestParseArgs::test_rejects_invalid_days` (parametrize) | `--date 2026-03-11` (今日)、`--to` が今日以降、`--from` が `--to` より後、`--date` と `--from` の併用、`--from` だけ、`--to` だけ、`--date 2026-13-01` で、`SystemExit` の code が 2 | 2.5 |
| `TestDayWindow::test_covers_one_day_in_tokyo` | `day_window(2026-03-10)` を UTC に直すと `2026-03-09T15:00Z` と `2026-03-10T15:00Z` | 2.4 |
| `TestFormatDays::test_joins_consecutive_days` | 3/1、3/2、3/3、3/5 → `"2026-03-01..2026-03-03, 2026-03-05"` | |

- [ ] **Step 2:** `uv run pytest tests/ingestion/test_todoist_args.py -q` が import error で失敗することを確かめる。
- [ ] **Step 3:** 3 つの関数を実装する。command は省略できる位置引数 (`nargs="?"`、`choices`) にする。
- [ ] **Step 4:** 同じ command が通ることを確かめる。
- [ ] **Step 5:** `feat: parse the target days of the Todoist ingest` で commit する。

### Task 2: fetch と、先に使い始めるための入口

**Files:**

- Modify: `ingestion/todoist.py`、`tests/ingestion/conftest.py`、`README.md`
- Create: `tests/fixtures/todoist/responses.json`、`tests/ingestion/todoist_helpers.py`
- Test: `tests/ingestion/test_todoist_fetch.py`

**Interfaces:**

- Consumes: `TIMEZONE`、`parse_args`、`day_window`、`format_days`
- Produces:
  - `BASE_URL = "https://api.todoist.com/api/v1/"`、`TOKEN_ENV = "TODOIST_API_TOKEN"`
  - `EVENT_KEYS = ("activities", "completed_tasks")`
  - `SNAPSHOT_KEYS = ("stats", "tasks", "projects", "projects_archived", "sections", "labels")`
  - `fetch(days: list[dt.date], raw_dir: Path, token: str, now: dt.datetime) -> list[Path]`。書いた file の path を返す。
  - `default_raw_dir() -> Path`。`default_lake_dir() / "raw" / "todoist"`。
  - `main(argv: list[str] | None = None) -> int`。この task では `fetch` だけが動き、`load` と省略時は「まだ実装していない」と stderr に出して 2 を返す。token がなければ環境変数の名前を stderr に出して 2 を返す。
  - test 用: `todoist_helpers.DAY = dt.date(2026, 3, 10)`、`NOW = dt.datetime(2026, 3, 11, 6, 0, tzinfo=TIMEZONE)`、`responses() -> dict[str, list]` (毎回新しい copy)
  - test 用の fixture `todoist_api`: `requests` (path と query の dict の一覧)、`pages` (返す応答。test が書き換える)、`fail(path, status, body)` を持つ。

**決めたこと:**

- raw file の中身は `{"fetched_at": "<UTC の ISO 8601>", "date": "YYYY-MM-DD", "responses": {<key>: [<ページ>, ...]}}` である。`stats` もページ 1 つの配列にする。
- 取得の順は、対象日の新しい順である。対象日が昨日なら、その日の出来事の file を書いた直後に状態を取り、それから残りの日に進む。一番惜しいデータから先に守るためである。
- ページは `page.response.json()` をそのまま残す。`paginate` の `data_selector` には、完了タスクは `items`、ほかは `results` を渡す。
- 書き込みは、同じ directory に `NamedTemporaryFile(delete=False, suffix=".tmp")` で書いて閉じ、`os.link` で本来の名前を付けてから一時 file を消す。`os.link` は、同じ名前の file があれば失敗する。権限は一時 file の 0600 が引き継がれる。
- 403 は、応答の JSON の `error_tag` が `PREMIUM_ONLY` のときだけ「取れない日」とする。

- [ ] **Step 1: fixture と helper を書く**

`responses.json` は、`DAY` (`Asia/Tokyo`) の出来事と、翌朝の状態を表す。次を含める。

- `activities`: 2 ページ。1 ページ目の `next_cursor` は `"c1.x"`、2 ページ目は `null`。繰り返しの `item:completed`、`item:updated`、UTC では前日の `2026-03-09T15:30:00.000000Z` の行を含む。
- `completed_tasks`: 1 ページで、`next_cursor` の key はない。`due` が `null` の行を含む。
- `tasks`: 2 ページ。`due` に 3 つの形式をすべて含め、`deadline` は全行 `null` にする。
- `projects` と `projects_archived`: 各 1 行以上。`public_key` は `"fixture-public-key"`。
- `sections`、`labels`: 各 1 行以上。
- `stats`: spec の列に加え、`project_colors` と、`goals.user` に `"Fixture Name"` を持つ。

`todoist_api` は `requests.adapters.HTTPAdapter.send` を monkeypatch し、URL の path から key を引いて `requests.Response` を返す。`cursor` があれば次のページを返す。対象日が `DAY` でない出来事の request には、空のページを返す。登録していない host と path は `AssertionError` にする。

- [ ] **Step 2: test を書く**

| class と test | 確かめること | 基準 |
|---|---|---|
| `TestFetch::test_saves_every_page_in_one_file_per_kind` | `fetch([DAY], ...)` が `events/2026-03-10/20260310T210000Z.json` と `snapshots/2026-03-11/20260310T210000Z.json` を書く。`activities` は 2 ページ、`date` は path と同じ、一覧の request はすべて `limit=200`、file の mode は 0600 | 2.1 |
| `TestFetch::test_keeps_only_complete_files_when_an_endpoint_fails` | `/labels` を 400 にすると `HTTPError`。出来事の file だけがあり、`snapshots/` の下に file がない (`.tmp` も) | 2.2 |
| `TestFetch::test_drops_the_excluded_values` | 2 つの file の本文に `fixture-public-key`、`Fixture Name`、`project_colors` がなく、`goals.daily_goal` はある | 2.3 |
| `TestFetch::test_requests_each_day_from_midnight_in_tokyo` | 3/9 と 3/10 を渡すと、`date_from`/`date_to` と `since`/`until` が、両日とも `day_window` と同じ時刻になり、新しい日が先に来る | 2.4 |
| `TestFetch::test_skips_snapshots_when_yesterday_is_not_included` | `fetch([2026-03-08], ...)` は状態の endpoint を呼ばず、`snapshots/` を作らない | 2.6 |
| `TestFetch::test_skips_activities_older_than_seven_days` | `now` を 3/11 00:00 (`TIMEZONE`) とし、3/3 と 3/4 を渡す。`/activities` の request は 3/4 だけ、3/3 の `activities` は `null`、完了タスクは両日とも取る。stderr に `2026-03-03` が出る | 2.7 |
| `TestFetch::test_records_activities_as_missing_when_the_plan_forbids_them` | 3/8 の `/activities` が 403 `PREMIUM_ONLY` なら `null` で続け、stderr に日付が出る | 2.7 |
| `TestFetch::test_fails_when_activities_are_forbidden` (parametrize) | 昨日の 403 `PREMIUM_ONLY` と、3/8 の 403 で別の `error_tag` は、`HTTPError` | 2.7 |
| `TestFetch::test_refuses_to_overwrite_a_raw_file` | 同じ `now` で 2 回目は `FileExistsError`。1 回目の中身は変わらない | |
| `TestFetch::test_hides_the_token_when_unauthorized` | 全 path を 401 にし、`caplog` を DEBUG にする。例外の message、stdout、stderr、log に token がない。送った header には入っている | 2.8 |
| `TestMain::test_fails_without_a_token` | `fetch` は 2 を返し、stderr に `TODOIST_API_TOKEN` が出て、request は 0 件 | |

- [ ] **Step 3:** `uv run pytest tests/ingestion/test_todoist_fetch.py -q` が失敗することを確かめる。
- [ ] **Step 4:** `fetch`、`default_raw_dir`、`main` を実装する。
- [ ] **Step 5:** 同じ command が通ることを確かめる。
- [ ] **Step 6: README.md に「Todoist の取り込み」を足す**

「MoneyForward の取り込み」の後に置き、人間が repo の root で行う作業だと書く。この時点では fetch だけを書く。command の例は次の形にする。

```bash
TODOIST_API_TOKEN="op://<vault>/<item>/credential" op run -- uv run python -m ingestion.todoist fetch --from 2026-01-01 --to <昨日>
```

毎日の command (日付なし)、保存先、raw file を消さないこと、操作ログは抜けた日を 7 日以内に実行し直せば埋まるが状態は埋まらないこと、も書く。

- [ ] **Step 7:** `bash init.sh` が exit 0 になることを確かめ、`feat: save Todoist API responses as raw files` で commit する。
- [ ] **Step 8: 本人に fetch の実行を依頼する**

上の command を渡し、結果として、成功したか、操作ログが取れなかった日、error の `error_tag` だけを聞く。raw file の中身は見ない。返事を待つ間は Task 3 に進む。1 日単位の指定で操作ログが取れないと分かったら、spec の「未確定のこと」のとおり、期間なしで取って対象日で分ける形に直す。

### Task 3: raw file の検証と変換

**Files:**

- Modify: `ingestion/todoist.py`、`tests/ingestion/todoist_helpers.py`
- Test: `tests/ingestion/test_todoist_parse.py`

**Interfaces:**

- Consumes: `EVENT_KEYS`、`SNAPSHOT_KEYS`、`day_window`、`format_days`、raw file の形式
- Produces:
  - `class TodoistFormatError(ValueError)`
  - `COLUMNS: dict[str, dict[str, str]]`。table 名 → 列名 → dlt の型 (`text`、`bigint`、`bool`、`timestamp`、`double`、`json`)。中身は spec の「列」の表のとおりで、`snapshot_date` と `_source_file_name` は含めない。
  - `PRIMARY_KEYS: dict[str, list[str]]`。spec の「bronze の table」の表のとおり。
  - `read_tables(raw_dir: Path, days: list[dt.date]) -> dict[str, list[dict[str, Any]]]`。7 つの table 名をすべて key に持つ。
  - test 用: `todoist_helpers.write_raw(raw_dir, kind, date, fetched_at="20260310T210000Z", **overrides) -> Path`。`kind` は `"events"` か `"snapshots"`。`overrides` は `responses` の key ごとの差し替えで、落とす値は除いて書く。

**決めたこと:**

- 型ごとの変換は次のとおりである。どの型も `null` と key の欠けは `None` にする。ただし `PRIMARY_KEYS` の列と `event_date` では失敗させる。

| 型 | 受け入れる値 |
|---|---|
| `text` | 文字列。真偽値でない整数は文字列にする。空の文字列はそのまま残す (API は `null` と区別している) |
| `bigint` | 真偽値でない整数 |
| `double` | 真偽値でない整数と小数 |
| `bool` | 真偽値 |
| `timestamp` | `datetime.fromisoformat` で読め、timezone のある文字列。UTC に直す |
| `json` | object か配列 |

- 行は、file を取得時刻の古い順に読み、`PRIMARY_KEYS` をまとめる key とする dict に入れる。後の行が前の行を上書きする。`projects` は `projects`、`projects_archived` の順に読む。
- `_source_file_name` は、`raw_dir` からの相対 path (`events/2026-03-10/20260310T210000Z.json`) にする。file 名だけでは、出来事と状態を区別できないためである。
- 知らない key の警告は、table と key の組ごとに 1 回だけ出す。
- message の形は `<相対 path>: <raw の key>: row <1 からの番号>: column <列>: <理由>` とし、元の例外は `from None` で切る (`fromisoformat` の message は値を含む)。

- [ ] **Step 1: test を書く**

| class と test | 確かめること | 基準 |
|---|---|---|
| `TestReadTables::test_converts_the_fixture_rows` | 7 つの table の行数が fixture と一致する。`event_date` は UTC の datetime、`snapshot_date` は 2026-03-11、`due` は dict のまま、`projects` に両方の endpoint の行がある | |
| `TestReadTables::test_keeps_the_archived_project_when_listed_twice` | 同じ `id` が両方にあれば 1 行で、`is_archived` は true | |
| `TestReadTables::test_accepts_equivalent_values` (parametrize) | 整数の `object_id` は文字列になる。`2026-03-10T09:00:00+09:00` は UTC の 0 時になる。key の欠けた `section_id` は `None` になる | |
| `TestReadTables::test_rejects_malformed_input` (parametrize) | 操作ログの `id` が `null`、`priority` が文字列、`checked` が `"true"`、timezone のない `added_at`、`responses` に `labels` がない、ページに `results` がない、行が object でない、`date` が path と違う、で `TodoistFormatError`。`match` は列名か key | 3.7 |
| `TestReadTables::test_rejects_files_that_are_not_json` | 途中で切れた JSON で `TodoistFormatError` | 3.7 |
| `TestReadTables::test_rejects_events_outside_the_day` (parametrize) | `event_date` が翌日の 0 時ちょうど、`completed_at` が前日の 23:59:59 (`Asia/Tokyo`) | 3.7 |
| `TestReadTables::test_hides_values_in_errors` | タスク名を持つ行の `added_at` を `"secret-value"` にすると、traceback 全体 (`traceback.format_exception`) に、その値もタスク名もない | 3.7 |
| `TestReadTables::test_warns_about_unknown_keys_once` | 全タスクに `new_key: "secret-value"` を足すと成功し、stderr に `tasks` と `new_key` が 1 回だけ出て、値は出ない | 3.8 |
| `TestReadTables::test_fails_when_events_are_missing` | `events/<対象日>/` がなければ `TodoistFormatError`、message に日付 | 3.10 |
| `TestReadTables::test_reports_days_without_a_snapshot` | `snapshots/` がなければ状態の table は空で、stderr に `2026-03-11` が出る | |
| `TestReadTables::test_ignores_temporary_files` | 壊れた `x.tmp` があっても成功する | |

- [ ] **Step 2:** `uv run pytest tests/ingestion/test_todoist_parse.py -q` が失敗することを確かめる。
- [ ] **Step 3:** 実装する。
- [ ] **Step 4:** 同じ command が通ることを確かめる。
- [ ] **Step 5:** `feat: validate and convert the Todoist raw files` で commit する。

### Task 4: load、続けての実行、文書

**Files:**

- Modify: `ingestion/todoist.py`、`README.md`、`docs/references/api/todoist.md`
- Test: `tests/ingestion/test_todoist_pipeline.py`

**Interfaces:**

- Consumes: `fetch`、`read_tables`、`COLUMNS`、`PRIMARY_KEYS`、`parse_args`、`default_raw_dir`、`ingestion.money_forward` の `lake_destination(lake_dir: Path)` と `default_lake_dir()`
- Produces:
  - `PIPELINE_NAME = "dozou_todoist"`、`DATASET_NAME = "brz_todoist"`
  - `load(days: list[dt.date], raw_dir: Path, lake_dir: Path) -> dict[str, int | None]`。table ごとの行数で、table がなければ `None`。
  - 完成した `main`。`run` は fetch の後に同じ対象日で load する。行数は MoneyForward と同じ形 (`brz_todoist.tasks: 3 rows`、`no table yet`) で stdout に出す。

**決めたこと:**

- `read_tables` を終えてから `lake_destination` を呼ぶ。検証に失敗したとき、lake の directory も作らない。
- dlt の `pipelines_dir` は `tempfile.TemporaryDirectory()` にし、行数もその中で数える。
- `merge_key="snapshot_date"` は `tasks`、`projects`、`sections`、`labels` だけに付ける。
- 列の hint は `COLUMNS` に `_source_file_name` (`text`) と、状態の table では `snapshot_date` (`date`) を足したものにする。

- [ ] **Step 1: test を書く**

行を比べるときは、`_dlt` で始まる列を除く。lake は素の DuckDB の `ATTACH 'ducklake:sqlite:<catalog>' AS dozou` で読む。

| class と test | 確かめること | 基準 |
|---|---|---|
| `TestLoad::test_creates_tables_with_fixed_names_and_types` | 7 つの table の `DESCRIBE` が、`COLUMNS` から作った期待と一致し、余分な table がない。`bigint` → `BIGINT`、`timestamp` → `TIMESTAMP WITH TIME ZONE` など。`tasks.deadline` もある。`activities` と `productivity_stats` の列名は test に直接書き、`COLUMNS` の誤りも見つける | 3.1 |
| `TestLoad::test_changes_nothing_when_a_day_is_reloaded` | 2 回 load しても全 table の行が同じ | 3.2 |
| `TestLoad::test_loads_only_the_requested_days` | 3/9 と 3/10 の file を置き、3/10 だけを load すると 3/9 の行がない。続けて 3/9 を load しても 3/10 の行は変わらない | 3.3 |
| `TestLoad::test_gives_the_same_rows_for_a_range_and_single_days` | 2 つの lake で、期間の指定と 1 日ずつの結果が一致する | 3.3 |
| `TestLoad::test_replaces_the_snapshot_of_the_same_day` | load の後に、タスクを 1 件減らし 1 件の `content` を変えた 2 つ目の状態の file を足して load すると、その日の `tasks` が 2 つ目と一致し、別の日の `tasks` は変わらない | 3.4 |
| `TestLoad::test_keeps_activities_when_a_later_file_has_none` | 2 つ目の出来事の file が `activities: null` で、完了タスクの `content` が違う。操作ログは残り、完了タスクは新しい値で、行数は同じ | 3.5 |
| `TestLoad::test_keeps_both_completions_of_a_task` | 同じ `id` を 3/9 と 3/10 に完了した 2 行が残り、3/9 を load し直しても 3/10 の行は変わらない | 3.6 |
| `TestLoad::test_fails_without_loading_when_a_file_is_invalid` | load の後に、壊れた 2 つ目の file を足すと `TodoistFormatError`。全 table の行が前後で同じ | 3.7 |
| `TestLoad::test_creates_no_lake_when_the_first_load_is_invalid` | 初回が不正なら lake の directory がない | 3.7 |
| `TestLoad::test_loads_the_requested_day_after_a_failed_load` | `dlt.Pipeline.load` を 1 回だけ例外にして 3/9 の load を失敗させ、次に 3/10 を load すると 3/10 の行が入る | 3.9 |
| `TestLoad::test_accepts_a_day_without_events` | 3/10 を load した後、出来事が 0 件の 3/9 を load しても成功し、行は変わらない | |
| `TestMain::test_fetches_and_loads_yesterday` | `main([])` が 0 を返し、stdout に `brz_todoist.activities:` と行数が出る | |
| `TestMain::test_does_not_load_when_the_fetch_fails` | `/labels` を 400 にすると `HTTPError` で、lake の catalog がない | 4 |
| `TestMain::test_loads_without_a_token` | raw file を置き、token なしの `main(["load", "--date", ...])` が 0 を返し、request は 0 件 | |

失敗の test で `dlt.Pipeline.load` を差し替えるのは、load の途中の失敗を確実に起こすためで、ほかの部分は本物を動かす。
`main` の test は、環境変数 `DOZOU_LAKE_DIR` を `tmp_path` に向け、`main` が使う現在時刻を `monkeypatch` で `NOW` にする。そのために、現在時刻は module の関数 `_now() -> dt.datetime` から取る。

- [ ] **Step 2:** `uv run pytest tests/ingestion/test_todoist_pipeline.py -q` が失敗することを確かめる。
- [ ] **Step 3:** 実装する。
- [ ] **Step 4:** `uv run pytest tests/ingestion -q` が通ることを確かめる。
- [ ] **Step 5: 文書を直す**

README.md の節を完成させる。毎日の command から `fetch` を外し、`load` だけの実行、日付の指定、raw file と lake が backup の対象であることを足す。
`docs/references/api/todoist.md` の「取り込む範囲」の表で、操作ログと完了タスクを「対象日ごとに、その日の分を取る」とし、初回は 2026-01-01 からと書く。「取得の方法と table の設計は決めていない」は、spec への link に置き換える。

- [ ] **Step 6:** `bash init.sh` が exit 0 になることを確かめ、`feat: load the Todoist raw files into bronze` で commit する。

### Task 5: review、証拠、PR

- [ ] **Step 1:** branch 全体の review、`/ponytail-review`、`/security-review` を行い、AGENTS.md の規則で指摘を扱う。
- [ ] **Step 2:** 本人に、実際の API で 2026-01-01 から昨日までの取り込みと、同じ日の 2 回目の実行を依頼する (基準 6.1、6.2)。table ごとの行数と、警告に出た key の名前だけを受け取る。repo は公開なので、正確な行数は文書に書かない。
- [ ] **Step 3:** `bash init.sh` を実行し、`feature_list.json` に `evidence`、`testedAt` を書いて `status` を `pass` にする。本人の確認が済むまでは `in-progress` のままにする。
- [ ] **Step 4:** `claude-progress.md` に session の entry を足し、commit、push して PR を作る。PR の本文に `Closes #41` を入れる。
