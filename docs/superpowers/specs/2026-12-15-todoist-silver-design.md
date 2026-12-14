# Todoist の silver model の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-15) |
| 作成日 | 2026-12-15 |
| 規模 | project (1 branch) |
| feature | `todoist-silver` |
| Issue | <https://github.com/soonraah/dozou/issues/43> |
| 関連文書 | [todoist-ingest の spec](2026-12-13-todoist-ingest-design.md) / [todoist.md](../../references/api/todoist.md) / [data-modeling.md](../../references/data-modeling.md) / [naming.md](../../references/naming.md) |

## 目的

`brz_todoist` の 7 つの table から、dbt で `slv_todoist` の model を作る。
後で gold から、繰り返しを含むタスク完了数の推移と、生産性の統計を見られるようにするためである。
あわせて、時刻の column の型を、silver 以降のすべての table に効く規則として決める。

## 目標と非目標

目標は次のとおりである。

- gold が JSON を読まずに済むよう、形の分かっている JSON をすべて column か table に展開する。
- 日付の column の値が、読む session の `TimeZone` によって変わらない。
- bronze の行を捨てず、集計もしない。

次のものは対象にしない。

- gold 以降の model と可視化。完了数を `activities` と `completed_tasks` のどちらから数えるかも gold で扱う。数え方は [todoist.md](../../references/api/todoist.md) で決めてある。
- 定期実行。
- bronze の table と `ingestion/` の変更。

避けることは、変換できない値を黙って `NULL` にすることである。

## 方式の選択

### 時刻の型

| 案 | 内容 | 利点と欠点 |
|---|---|---|
| A (採用) | `TIMESTAMPTZ` のまま残し、日本時間の日付の column を足す | 時点が一意に決まる。日付の column を使わずに cast すると、session によってずれる |
| B | 日本時間の `TIMESTAMP` に変換する | そのまま日付にできる。値から timezone が分からない |
| C | UTC の `TIMESTAMP` に変換する | 値が session によらない。そのまま日付にすると UTC の日になる |

本人が案 A を選んだ (2026-12-15)。

### JSON の展開

| 案 | 内容 | 利点と欠点 |
|---|---|---|
| 1 | 展開しない | 変更が最も小さい。gold が毎回 JSON を読む |
| 2 | 完了数と統計に要る分だけ展開する | model が 8 つで済む。ほかの値は要るときに足す |
| 3 (採用) | すべて展開する | 後から足す手間がない。使う予定のない model と test が増える |

agent は案 2 を推し、本人が案 3 を選んだ (2026-12-15)。

## 設計

### 時刻の規則

次の規則を `data-modeling.md` に足し、column 名は `naming.md` に足す。

- 時点を表す値は `TIMESTAMPTZ` で持ち、`<出来事>_at` とする。
- 集計に使う出来事には、日本時間の日付の column `<出来事>_date` を silver で足す。gold 以降はこれを使い、時刻から日付を作り直さない。
- 時刻を日付にするときは、必ず `AT TIME ZONE 'Asia/Tokyo'` を明示する。silver は view なので、日付への変換は読む側の session で計算される。dbt の session を固定しても、DuckDB UI などから読む結果は守れない。
- 時点を表さない値は `TIMESTAMPTZ` にしない。日付だけの値は `DATE` (`<出来事>_date`)、timezone のない時刻 (floating) は `TIMESTAMP` とし、`<出来事>_local_datetime` とする。

`transformation/profiles.yml` では、dbt の session の `TimeZone` を `UTC` に固定する。
`Asia/Tokyo` の Mac では、変換を書き忘れても test が通ってしまうためである。
この設定が unit test にも効くことは、小さな dbt project で確かめた。

### model

すべて view で、`transformation/models/silver/todoist/` に置く。

| model (`todoist__` を省く) | 1 行 | primary key | 読む bronze |
|---|---|---|---|
| `activities` | 1 つの出来事 | `activity_id` | `activities` |
| `completed_tasks` | タスクの 1 回の完了 | `task_id`、`completed_at` | `completed_tasks` |
| `tasks` | 取得した日ごとの未完了タスク | `snapshot_date`、`task_id` | `tasks` |
| `projects` | 取得した日ごとのプロジェクト | `snapshot_date`、`project_id` | `projects` |
| `sections` | 取得した日ごとのセクション | `snapshot_date`、`section_id` | `sections` |
| `labels` | 取得した日ごとの label | `snapshot_date`、`label_id` | `labels` |
| `productivity_stats` | 取得した日ごとの統計 | `snapshot_date` | `productivity_stats` |
| `productivity_daily_completions` | 取得した日と対象日ごとの完了数 | `snapshot_date`、`completed_date` | `days_items` |
| `productivity_daily_project_completions` | 上をプロジェクトに分けた完了数 | 上と `project_id` | `days_items` |
| `productivity_weekly_completions` | 取得した日と週ごとの完了数 | `snapshot_date`、`week_start_date` | `week_items` |
| `productivity_weekly_project_completions` | 上をプロジェクトに分けた完了数 | 上と `project_id` | `week_items` |
| `productivity_karma_days` | 取得した日と対象日ごとの平均 karma | `snapshot_date`、`karma_date` | `karma_graph_data` |
| `productivity_karma_updates` | 取得した日ごとの karma の増減 | `snapshot_date`、`update_no` | `karma_update_reasons` |

下の 6 つは、`productivity_stats` の JSON の列を 1 行ずつに分けたものである。
全体の完了数とプロジェクトごとの完了数を別の model にするのは、粒度が違うためである。
1 つにまとめると、プロジェクトの内訳が空の日の合計が消える。

`update_no` は配列の中の位置 (1 から) である。API の定義では、karma の増減の時刻が `null` になりうるので、key に使わない。

#### 重なる期間

統計には毎回、直近 7 日分と 4 週分が入るので、同じ対象日が複数の `snapshot_date` に出る。
`productivity_` で始まる、日、週、karma の日の 5 つの model に `is_latest_snapshot` を足し、その対象を含む最新の取得の行だけを true にする。
プロジェクトごとの model でも、最新かどうかは対象日 (週) の単位で決め、その後でプロジェクトに分ける。
プロジェクトの単位で決めると、後の取得で内訳から消えたプロジェクトの古い行が、最新として残るためである。

`productivity_karma_updates` には足さない。時刻が `null` になりうるので、同じ増減かどうかを確実には判定できない。description に、複数の取得に同じ増減が出ることを書く。

### column

次の規則で bronze の column を写す。

- `_` で始まる column は持ち込まない。
- `id` は `<entity>_id` に、`event_date` は `occurred_at` に変える。
- 真偽値と件数の名前を `naming.md` に合わせ、予約語の `order` を避ける。
- ほかの名前と値は変えない。`activities` の `item` (タスク) と `note` (コメント) も、値を置き換えず description で説明する。

| bronze | silver |
|---|---|
| `checked` | `is_completed` |
| `inbox_project` | `is_inbox` |
| `public_access` | `is_public` |
| `completed_count` (タスク) | `num_completions` |
| `postponed_count` | `num_postponements` |
| `note_count` | `num_notes` |
| `completed_count` (統計) | `num_completed_tasks` |
| `labels.order` | `label_order` |

日本時間の日付は、`activities.occurred_date` と `completed_tasks.completed_date` だけに足す。
`snapshot_date` は取得した日であり、対象日の翌日である。対象日の column は足さず、この意味を description に書く。

#### 期限 (`due`)

`tasks` と `completed_tasks` の `due` を、次の column に分ける。

| column | 型 | 終日 | floating | timezone 固定 |
|---|---|---|---|---|
| `due_date` | `DATE` | 書かれた日付 | 書かれた日付 | 日本時間の日付 |
| `due_local_datetime` | `TIMESTAMP` | `NULL` | 書かれた時刻 | `NULL` |
| `due_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | その時点 |

ほかに `due_timezone`、`due_string`、`due_lang`、`is_recurring` を足す。
期限のないタスクでは、`is_recurring` を含めてすべて `NULL` になる。

#### そのほかの JSON

| 元の column | 展開先 |
|---|---|
| `labels` (タスク) | `labels` (`VARCHAR[]`) |
| `deadline` | `deadline_date`、`deadline_lang` |
| `duration` | `duration_amount`、`duration_unit` |
| `access` (プロジェクト) | `access_visibility`、`access_configuration` (中の形が種類ごとに違うので JSON) |
| `goals` | `user_id`、`daily_goal`、`weekly_goal`、`ignore_days` (`BIGINT[]`)、`is_vacation_mode`、`is_karma_disabled` |
| `goals` の連続達成 6 種類 | `<current、last、max>_<daily、weekly>_streak_` に `count`、`start_date`、`end_date` を続けた 18 column |
| `karma_update_reasons` | `updated_at`、`new_karma`、`positive_karma`、`negative_karma`、`positive_karma_reasons`、`negative_karma_reasons` (理由は `BIGINT[]`) |
| `extra_data` | 下の表の column と、`extra_data` (JSON のまま) |

文字列や数の配列は、table に分けず list 型の column にする。
`duration` は分と日の両方がありうるので、`naming.md` の通貨と同じく、量と単位を並べて持つ。

展開し終えた JSON の column は silver に残さない。
`extra_data` だけは残す。形が出来事ごとに違い、API が key を足しうるためである。

#### 操作ログの `extra_data`

| 種類 | key |
|---|---|
| 文字列 | `name`、`last_name`、`content`、`last_content`、`description`、`last_description`、`client`、`responsible_uid`、`last_responsible_uid`、`source_project_id`、`destination_project_id`、`section_id`、`last_section_id`、`added_by_uid`、`completed_date_source` |
| 整数 | `priority`、`last_priority`、`child_order`、`note_count` (`num_notes` に変える) |
| 真偽値 | `is_recurring`、`has_time`、`was_overdue` (`is_overdue_at_completion` に変える) |
| 配列 | `labels`、`last_labels` |
| 所要時間 | `duration`、`duration_unit`、`last_duration`、`last_duration_unit` (量は `duration_amount`、`last_duration_amount` に変える) |
| 期限 | `due_date`、`last_due_date`、`completed_due_date` (下の表) |
| 形式が未確認 | `completed_due_date_local`、`date_added`、`deadline`、`last_deadline` (下の説明) |

key がない行は `NULL` にする。
`is_recurring` がない行も `false` とはみなさない。実データの完了の一部にも、この key がない行があった。

期限の形式は公式の定義にないので、本人が実データの形だけを確かめた (2026-12-15)。
直近の操作ログでは、3 つの key の値はすべて `T14:59:59` の UTC で、日本時間の 23:59:59 だった。
同じ日に見たタスクの `due` は、すべて終日だった。
終日の期限は、操作ログではその日の終わりの時刻で入るとみなし、次の column に分ける。

| key | `TIMESTAMPTZ` (元の値) | `DATE` (日本時間) |
|---|---|---|
| `due_date` | `due_at` | `due_date` |
| `last_due_date` | `last_due_at` | `last_due_date` |
| `completed_due_date` | `completed_due_at` | `completed_due_date` |

`tasks` の `due_at` は終日のとき `NULL` だが、`activities` の `due_at` は 23:59:59 になる。
完了以外の出来事には `has_time` がなく、終日かどうかを区別できないためである。この違いは description に書く。

`completed_due_date_local`、`date_added`、`deadline`、`last_deadline` は、値の形式を確かめていない。
型を推測せず文字列のまま、`completed_due_local_raw`、`added_raw`、`deadline_raw`、`last_deadline_raw` とする。
前の 2 つは `completed_due_at` とタスクの `added_at` から同じ内容が分かる見込みで、後の 2 つは Beginner では使えない機能の値である。

### 変換できない値

`try_cast` は使わず、変換できない値があれば query を失敗させる。
1 つの値で view 全体が読めなくなるが、黙って `NULL` にすると、件数の誤りに気付けないためである。
原本は bronze に残るので、model を直せば戻る。

### 使い捨ての lake

`load_fixture_bronze()` に Todoist の fixture の load を足す。
`init.sh`、`dbt_yaml.sh`、`sqlfluff.sh` と dbt の pytest は、すべてこの関数を使うので、ほかは変えない。
`tests/ingestion/todoist_helpers.py` の `write_raw` と `ingestion.todoist.load` を使う。この組み合わせで 7 つの table ができることは確かめた。

### test

- primary key に `unique` と `not_null` を付ける。複数の column の key は、`finance__fct_asset_snapshots` と同じく連結した値に `unique` を付ける。
- 日付への変換、`due` の 3 形式、`extra_data` の展開、`is_latest_snapshot` を dbt の unit test で確かめる。
- 行数と column、読む session による違いは、使い捨ての lake を使う pytest で確かめる。

### 文書

- `data-modeling.md` と `naming.md` に時刻の規則を足し、最終更新日を直す。
- README.md に `slv_todoist` の build の command を足し、fixture の説明に Todoist を含める。
- `todoist.md` に、実データで確かめた `extra_data` の key と期限の形式を足す。件数は書かない。
- `dbt_project.yml` の `dbt-osmosis` の `sources` に `todoist` を足す。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる。
2. pytest で、fixture の bronze から build した lake が次を満たす。
   1. 13 の model が `slv_todoist` の view になり、column 名と型がこの spec と一致する。
   2. 7 つの bronze の table に対応する model の行数が、bronze と一致する。
   3. `TimeZone` が `UTC` の session と `Asia/Tokyo` の session で、どの `DATE` の column も同じ値になる。
   4. 2 回 build しても、値が変わらない。
   5. 13 の model の primary key の test が実行され、通る。
3. dbt の unit test で次を確かめる。
   1. 日本時間と UTC で日付の違う時刻が、`occurred_date` と `completed_date` で日本時間の日付になる。
   2. `due` の終日、floating、timezone 固定、期限なしが、上の表のとおりになる。timezone 固定は、日本時間と UTC で日付の違う時刻で確かめる。
   3. `extra_data` の key がある行とない行で、値と `NULL` が正しく出る。`T14:59:59Z` の期限は、日本時間の同じ日の `DATE` になる。
   4. 重なる期間で、最新の取得の行だけが `is_latest_snapshot` になる。後の取得で内訳から消えたプロジェクトの古い行は、true にならない。
   5. プロジェクトの内訳が空の日も、`productivity_daily_completions` に合計が残る。
4. dbt の session の `TimeZone` が `UTC` である。3.1 の unit test は、`AT TIME ZONE` を外すと失敗する。
5. `data-modeling.md`、`naming.md`、`todoist.md`、README.md に上の内容がある。
6. 本人が実データの lake で `slv_todoist` を build し、すべての test が通る (人間が確認)。

## agent が決めたこと

- list 型の column を使い、label や理由の code を別の table に分けないこと。
- `extra_data` だけは JSON も残すこと。
- 完了数を合計とプロジェクト別の model に分けること。
- floating の時刻の名前を `<出来事>_local_datetime` とすること。
- 変換できない値で query を失敗させること。
- 形式を確かめていない 4 つの key を、文字列のまま `_raw` とすること。

## builder に任せること

- 共通の式 (`due` の展開、日本時間の日付) を macro にするか。
- test の分け方と fixture に足す架空の値。
- description の文面。
