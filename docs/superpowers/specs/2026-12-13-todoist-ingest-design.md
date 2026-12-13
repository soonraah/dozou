# Todoist のデータを bronze に取り込む設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認待ち |
| 作成日 | 2026-12-13 |
| 規模 | project (1 branch) |
| feature | `todoist-ingest` |
| Issue | <https://github.com/soonraah/dozou/issues/41> |
| 関連文書 | [todoist.md](../../references/api/todoist.md) / [data-pipeline.md](../../references/data-pipeline.md) / [data-modeling.md](../../references/data-modeling.md) / [03-refinement.md](../../strategies/personal-data-platform/03-refinement.md) |

## 目的

Todoist の API からデータを取得し、bronze に残す。
見たいものは、繰り返しを含むタスク完了数の推移と、生産性の統計である。
ほかの用途は決めていないので、後から取れなくなるデータを優先して残す。

繰り返しタスクの各回の完了日時は操作ログにだけ出て、Beginner では直近 7 日分しか取れない (実測)。
取得を始めるまで、古い記録から順に取れなくなる。

## 目標と非目標

目標は次のとおりである。

- Issue で決めた範囲のデータを、1 つの command で取得し、bronze に load する。
- 同じ日に何度実行しても、行が重複しない。
- 取得か検証に失敗したら、どの table にも load しない。
- load の完成を待たずに、取得だけを先に使い始められる。

次のものは対象にしない。

- 定期実行と、そのための S3、IAM、GitHub Actions の workflow。それまでは、本人が少なくとも 7 日に 1 回は手元で実行する。
- silver 以降の model、dbt の `sources:`、可視化。
- コメント、リマインダー、filter、`/user` の取得。
- raw file と DuckLake の backup の仕組み。

避けることは次のとおりである。

- token を repo、log、error の message、raw file に出すこと。
- bronze で SCD type 2 にすること、`append` を使うこと。

## 方式の選択

| 案 | 内容 | 利点と欠点 |
|---|---|---|
| 1 | API から memory を経て直接 load する | code が少ない。原本が残らず、変換の誤りを過去に遡って直せない。定期実行に移るときに取得と load を分け直す |
| 2 (採用) | raw file に保存してから load する | 原本から load し直せる。戦略の仮置き (Actions が S3 に書き、Mac が取り込む) にそのまま移れる。個人データの入った file が増える |
| 3 | 直接 load し、原本も控えとして保存する | 保存の手間は案 2 と同じで、定期実行に移るときの作り直しが残る |

本人が案 2 を選んだ (2026-12-13)。
操作ログだけを先に作る案もあったが、全部を 1 つの spec で作ることを本人が選んだ (同日)。

## 設計

### 流れ

```text
fetch: Todoist API → 全 endpoint を取得 → raw file 1 つ
load:  すべての raw file → 検証と型の変換 → DuckLake (dozou.brz_todoist)
```

| 要素 | 値 |
|---|---|
| code | `ingestion/todoist.py` |
| raw file の置き場所 | `<lake の directory>/raw/todoist/`。既定は `~/.local/share/dozou/raw/todoist/` |
| destination | MoneyForward と同じ DuckLake (`dozou`) |
| pipeline 名 | `dozou_todoist` |
| dataset (DuckDB の schema) | `brz_todoist` |

lake の directory は、MoneyForward と同じく `DOZOU_LAKE_DIR` で変えられる。
既定の置き場所は、agent が読めないように sandbox で塞いである。

`lake_destination` と `default_lake_dir` は `ingestion/money_forward.py` から import し、移動しない。

### 実行方法

本人が repo の root で実行する。
token は環境変数 `TODOIST_API_TOKEN` だけから読む。
`.dlt/secrets.toml` は使わない (平文を置かないという戦略の決定による)。

| command | 動作 |
|---|---|
| `python -m ingestion.todoist` | fetch と load を続けて行う。fetch に失敗したら load しない |
| `python -m ingestion.todoist fetch` | raw file を保存するだけ |
| `python -m ingestion.todoist load` | 保存済みの raw file を load するだけ。token は要らない |

fetch を含む 2 つの command には `--all-completed` を付けられる。
完了タスクを全期間分取る option で、初回に 1 回だけ使う。

`ingestion` を package として import するので、file の path ではなく `-m` で実行する。

### fetch

dlt の `rest_client` を使い、次の endpoint を GET で順に呼ぶ。

| raw の key | Endpoint | parameter |
|---|---|---|
| `activities` | `/activities` | 期間を指定しない (指定して 7 日を超えると 403 になる) |
| `stats` | `/tasks/completed/stats` | なし |
| `tasks` | `/tasks` | なし |
| `projects` | `/projects` | なし |
| `projects_archived` | `/projects/archived` | なし |
| `sections` | `/sections` | なし |
| `labels` | `/labels` | なし |
| `completed_tasks` | `/tasks/completed/by_completion_date` | `since`、`until` |

操作ログを最初に取る。
一覧の endpoint は `limit=200` で、`next_cursor` がなくなるまでめくる。
429 と 5xx は dlt の HTTP client の既定の再試行に任せる。
JSON の `retry_after` は読まない。

完了タスクの期間は次のとおりである。

- 通常は、取得時刻までの直近 30 日を取る。7 日に 1 回の実行を前提に、間隔が空いても抜けないように余裕を持たせる。
- `--all-completed` では、2007-01-01 (Todoist の公開年) から取得時刻までを、89 日ごとの切れ目のない期間に分けて取る。1 回の期間の上限が 3 か月のためで、request は約 80 回になる。
- 30 日を超えて実行しなかったときは、`--all-completed` をもう一度使えば埋まる。

次の値は、raw file に書く前に落とす。

- 統計の `goals.user` と `project_colors`
- プロジェクトの `public_key`

それ以外は、応答のまま残す。

### raw file

1 回の fetch を 1 file にする。

- file 名は `todoist_<取得時刻>.json` で、取得時刻は fetch を始めた時刻の UTC である (`todoist_20261213T043000Z.json`)。
- 中身は、取得時刻 (`fetched_at`) と、raw の key ごとの応答のページの配列 (`responses`) である。
- すべての取得が成功してから、一時 file に書いて rename する。途中で失敗したら file を残さない。
- 同じ名前の file があれば、上書きせずに失敗する。
- file は本人だけが読める権限 (0600) にする。

選択肢を示したときの図では、取得ごとの directory に複数の file を置いていた。
1 file にすると、取得が途中までのデータを load する心配がなく、S3 に移っても 1 回の書き込みで済むので、こちらに変える。

raw file は消さない。
7 日より前の操作ログと過去の日の全量は、ほかに原本がないためである。

### load

毎回、置き場所にあるすべての raw file を読む。
取り込み済みかどうかの状態は持たない。
file は 1 日に 1 つ程度しか増えず、小さいためである。

1. raw file を取得時刻の順に読み、すべての table の行に変換する。検証の誤りがあれば、dlt を動かす前に例外を出す。
2. `activities` と `completed_tasks` は、同じ `id` の行のうち取得時刻が最も新しいものを使う。毎日の table は、`snapshot_date` ごとに最も新しい file の行だけを使う。
3. dlt で 1 回の run として load する。

raw file が 1 つもなければ失敗させる。

終わったら table ごとの行数を表示する。
dlt は行のない table を作らないので、1 件もない種類 (label など) は、MoneyForward と同じく「no table yet」と表示する。

前回の load が途中で失敗していると、dlt の `pipeline.run` は残った package だけを load し、渡したデータを無視して終わる (dlt 1.32.0 の code で確かめた)。
そこで、run の前に残った package を捨てる。
毎回すべての raw file から作り直すので、捨てても失われるものはない。

### 検証

次の場合は run 全体を失敗させる。

- raw file が JSON として読めない、`responses` に上の表の key がない、ページに行の配列がない。
- key の列、日時の列 (操作ログの `event_date`、完了タスクの `completed_at`) がないか `null` である。操作ログの `id` は API の定義では `null` がありうるが、実測ではなかったので、出たら失敗させる。
- 値を列の型に変換できない。

次の場合は失敗させない。

- 下の表にない key が応答にある: load せず、table 名と key の名前だけを stderr に出す。API は列を予告なく足しうるが、値は raw file に残るので、後から列を足して load し直せる。
- key 以外の列が応答にない: NULL にする。

error の message には、file 名、table、行の番号、列名を入れ、タスク名などの値は入れない。

検証に失敗しても raw file は残る。
code を直して `load` を実行すれば、取得し直さずに済む。

### bronze の table

どの table も `merge` (strategy は `delete-insert`) で書く。

| table | 1 行 | `primary_key` | `merge_key` |
|---|---|---|---|
| `activities` | 出来事 | `id` | なし |
| `completed_tasks` | 完了タスク | `id` | なし |
| `productivity_stats` | 日 | `snapshot_date` | なし |
| `tasks` | 日ごとの未完了タスク | `snapshot_date`、`id` | `snapshot_date` |
| `projects` | 日ごとのプロジェクト | `snapshot_date`、`id` | `snapshot_date` |
| `sections` | 日ごとのセクション | `snapshot_date`、`id` | `snapshot_date` |
| `labels` | 日ごとの label | `snapshot_date`、`id` | `snapshot_date` |

`snapshot_date` は、`fetched_at` を `Asia/Tokyo` に直した日付である。
実行する環境の timezone に頼ると、GitHub Actions (UTC) に移したときに日付がずれるので、code の定数にする。

毎日の全量の 4 つの table は、同じ日に 2 回取得したら、後の取得だけを残す。
`merge_key` で日付ごと入れ替えるので、2 回の間に完了したタスクは、その日の行から消える。
この動作と JSON の列は、`ducklake` destination の spike で確かめた。

`projects` には、有効なものと archive 済みのものを入れ、`is_archived` で区別する。
両方の応答に同じ `id` があれば、archive 済みの方を使う。

#### 列

列名は API の key のままにする。
入れ子の値は、子の table に分けず、JSON の列 1 つにする。
子の table に分けると、出来事ごとに形の違う `extra_data` で列と table が増え続けるためである。

すべての table に `_source_file_name` (raw file の名前、text) を足す。
毎日の table には `snapshot_date` (date) も足す。
日時の文字列は timestamp (UTC) にする。
`due` の中の日時は、形式が 3 つあるので JSON のまま残す。

| table | 型 | 列 |
|---|---|---|
| `activities` | bigint | `id`、`extra_data_id` |
| | timestamp | `event_date` |
| | text | `object_type`、`object_id`、`event_type`、`parent_project_id`、`parent_item_id`、`initiator_id` |
| | JSON | `extra_data` |
| `tasks`、`completed_tasks` | text | `id`、`user_id`、`project_id`、`section_id`、`parent_id`、`added_by_uid`、`assigned_by_uid`、`responsible_uid`、`completed_by_uid`、`content`、`description`、`order_key` |
| | bigint | `priority`、`child_order`、`day_order`、`note_count`、`completed_count`、`postponed_count` |
| | bool | `checked`、`is_deleted`、`is_collapsed` |
| | timestamp | `added_at`、`updated_at`、`completed_at` |
| | JSON | `labels`、`due`、`deadline`、`duration` |
| `projects` | text | `id`、`name`、`description`、`color`、`icon`、`parent_id`、`creator_uid`、`role`、`view_style`、`order_key`、`default_order_key` |
| | bigint | `child_order`、`default_order` |
| | bool | `is_archived`、`is_deleted`、`is_favorite`、`is_frozen`、`is_shared`、`is_collapsed`、`inbox_project`、`can_assign_tasks`、`can_comment` |
| | timestamp | `created_at`、`updated_at` |
| | JSON | `access` |
| `sections` | text | `id`、`user_id`、`project_id`、`name`、`description`、`order_key` |
| | bigint | `section_order` |
| | bool | `is_archived`、`is_deleted`、`is_collapsed` |
| | timestamp | `added_at`、`updated_at`、`archived_at` |
| `labels` | text | `id`、`name`、`color`、`order_key` |
| | bool | `is_favorite` |
| `productivity_stats` | bigint | `completed_count` |
| | double | `karma`、`karma_last_update` |
| | text | `karma_trend` |
| | JSON | `days_items`、`week_items`、`karma_graph_data`、`karma_update_reasons`、`goals` |

列は、公式 docs の OpenAPI 定義 (2026-12-13 に取得) から取った。
workspace のプロジェクトだけにある列は、個人の account では出ないので入れない。

### 受け入れる制約

- 完了を取り消したタスクは、`completed_tasks` に残る。完了数は操作ログから数えるので、影響しない。
- 同じ日の 2 回目の取得で、ある種類が 1 件もなくなると、1 回目の行がその日に残る。`merge` は、load する行がない日付を消さないためである。
- 操作ログにはコメントの出来事も含まれ、`extra_data` にコメントの本文が入りうる。Issue は「全種類の出来事を取る」と「コメントは取り込まない」の両方を決めている。後者は `/comments` を呼ばないことと解釈し、出来事は絞らない。
- 複数の table への load が途中で失敗すると、一部の table だけが新しい状態になりうる。`load` を再実行すればそろう。
- ページをめくる間に Todoist の側で変更があると、行が重複したり抜けたりしうる。重複は load でまとめる。抜けた行は検知しない。

### 実装の順序

操作ログが古い方から取れなくなるので、fetch を先に完成させる。
fetch ができた時点で、本人がこの branch で `fetch --all-completed` を実行し、保存を始める。
load はその後に作る。

### test

- HTTP は mock し、架空の応答を返す。dlt、DuckDB、DuckLake は `tmp_path` に本物を作る。
- 架空の応答は `tests/fixtures/todoist/` に置く。
- test の書き方は `.claude/rules/pytest.md` に従う。

### 文書

README.md に「Todoist の取り込み」を足し、次を書く。

- 初回と通常の command。token は `op run` で渡す。
- 7 日に 1 回は実行すること。
- raw file と lake は backup の対象であり、raw file を消さないこと。

AGENTS.md の構成の表は、top-level の directory が増えないので変えない。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる (pytest を含む)。
2. pytest で、架空の応答に対して fetch が次を満たす。
   1. 複数のページをすべて取り、1 つの raw file に保存する。
   2. 途中の endpoint が失敗すると、raw file を残さずに失敗する。
   3. 落とすと決めた 3 つの値が raw file にない。
   4. 通常は直近 30 日、`--all-completed` では 2007-01-01 から取得時刻までを、切れ目も重なりもなく、1 回 3 か月以内で request する。
   5. 401 で失敗したとき、token が例外の message、stdout、stderr、log に出ない。
3. pytest で、架空の raw file に対して load が次を満たす。
   1. 7 つの table が、上の表の列名と型で作られる。値がすべて `null` の列も作られる。
   2. 同じ raw file で 2 回 load しても、業務の列の行数と値が変わらない。
   3. 同じ日の 2 つ目の raw file を足すと、毎日の table はその日の行が後の取得と一致し、ほかの日の行は変わらない。
   4. 期間の重なる raw file を足しても、`activities` と `completed_tasks` の `id` は重複せず、新しい取得の値になる。前の file にしかない行は残る。
   5. `snapshot_date` が `Asia/Tokyo` の日付になる (UTC の 15:00 の前後で確かめる)。
   6. 検証の失敗 (操作ログの `id` が `null`、型が違う、key がない、JSON として読めない) で run が失敗し、どの table も変わらない。message にタスク名が出ない。
   7. 知らない key があっても load は成功し、key の名前が stderr に出て、値は出ない。
   8. 前の load の package が残っていても、次の load は新しい raw file の行を load する。
4. pytest で、fetch に失敗したら load が動かないことを確かめる。
5. README.md に上の内容がある。
6. 本人が実際の API で初回の command を実行し、次を確かめる (人間が確認)。
   1. 7 つの table の行数 (1 件もない種類は「no table yet」) が表示され、知らない key の警告がないか、あれば内容を agent に伝える。
   2. 同じ日にもう一度、`--all-completed` なしで実行し、`productivity_stats` が 1 行のままで、`activities` と `completed_tasks` の行数が減らない。

## 未確定のこと

- `--all-completed` の 2007-01-01 を API が受け付けるか。実測したのは約 5 年前までである。拒否されたら、開始日の定数を変える。
- 操作ログの `id` が、長い期間でも `null` にならず重複しないか。

## builder に任せること

- module の中の分け方、関数名、message の文面。
- HTTP の mock の方法。
- 残った package の捨て方 (`abort_packages` を使うか、working directory を run ごとに作るか)。基準 3.8 を満たせばよい。
