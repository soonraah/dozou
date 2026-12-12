# Todoist API の調査

| 項目 | 内容 |
|---|---|
| 調査日 | 2026-12-12 |
| 対象 | Todoist API v1 の読み取り |
| 利用中のプラン | Beginner (無料) |
| 確かめ方 | 公式の API docs (埋め込みの OpenAPI 定義を含む) と help を読んだ。token を使った呼び出しはしていない |

## この文書の位置づけ

Todoist のデータを取り込む pipeline を設計するための、API の仕様の調査結果である。
取り込む対象や方式は決めていない。
docs だけでは分からなかったことは「未確認のこと」にまとめた。

「Beginner での制約」と「繰り返しタスクの完了」の 2 つは、取れるデータの範囲を左右する。

## 接続

| 項目 | 内容 |
|---|---|
| Base URL | `https://api.todoist.com/api/v1/` |
| 認証 | `Authorization: Bearer <token>` header |
| 形式 | 応答は JSON。`/sync` だけは POST (`application/x-www-form-urlencoded`) で読む |
| ID | 数字ではない文字列 (`6XGgmFVcrG5RRjVr` など)。旧 API (Sync v9、REST v2) の ID は使えない |

### Token の種類

| 種類 | 取り方 | 権限 | 期限 |
|---|---|---|---|
| Personal API token | Todoist の設定の [Integrations](https://app.todoist.com/app/settings/integrations) で取る | 権限を絞る方法は docs に見当たらない | docs に記載が見当たらない |
| OAuth の access token | App Management Console で app を登録し、認可の flow を通す | scope で絞れる。読み取り専用は `data:read` | 新しく作った app では 1 時間。refresh token で更新する |

token が無効か期限切れのときは、401 と `error_tag` の `UNAUTHORIZED` が返る。

### Pagination

多くの一覧の endpoint は cursor 方式である。
`limit` の既定は 50、最大は 200 で、200 を超えると 400 になる。
応答の `next_cursor` を次の request の `cursor` に渡し、ほかの parameter は変えない。
cursor は長く保存しない。
ページをめくる間にデータが変わると、同じ行が 2 回出たり、抜けたりすることがある。

応答の形は endpoint によって違う。

| Endpoint | 行が入る key | 最後のページの `next_cursor` |
|---|---|---|
| 下の 2 つ以外の一覧 | `results` | `null` |
| `/tasks/completed/by_completion_date`、`/tasks/completed/by_due_date` | `items` | key がない |
| `/sections/archived` | `sections` | key がない |

完了タスクの 2 つの endpoint は、`limit` の最大が定義に書かれていない。

### Rate limit と error

- 数値が書かれているのは `/sync` だけで、ユーザーごとに 15 分あたり full sync 100 回、incremental sync 1000 回である。
- 通常の request は 15 秒で timeout する。
- 制限を超えると 429 が返る。
- error の JSON の `error_extra.retry_after` に、待つ秒数が入ることがある。429 以外の error にも付く。

## Beginner での制約

| 項目 | Beginner | Pro |
|---|---|---|
| 操作ログの履歴 | 直近 1 週間 | 2019-01-20 以降のすべて |
| 有効な個人プロジェクト | 5 | 300 |
| Deadline、所要時間 (duration) | 使えない | 使える |
| Custom reminder | 使えない | 使える |
| 自動 backup | 使えない | 使える |
| コメント、label、サブタスク | 使える | 使える |
| 完了タスクの表示 | 使える | 使える |

操作ログは、Beginner でも表示が 7 日に限られるだけで、Todoist の側には残っている。
Pro に上げると、過去の分も見られるようになる。
有料プランから Beginner に下げると、5 を超えた個人プロジェクトは読み取り専用になる。

完了タスクには、操作ログのような期間の制限は help に見当たらない。

料金ページでは deadline と所要時間は Beginner で使えないが、API docs の無料プランの例では `deadlines` と `durations` が `true` になっている。
自分の account での値は、`/sync` の `user_plan_limits` で分かる。
`activity_log_limit` は、操作ログを遡れる日数である (`-1` は無制限)。

## 取れるデータ

path は Base URL からの相対で書く。

| データ | Endpoint | 範囲と条件 |
|---|---|---|
| 未完了タスク | `/tasks` | 有効なタスクのすべて |
| 完了タスク (完了日) | `/tasks/completed/by_completion_date` | `since` と `until` が必須。期間は最大 3 か月 |
| 完了タスク (期限日) | `/tasks/completed/by_due_date` | `since` と `until` が必須。期間は最大 6 週間 |
| 生産性の統計 | `/tasks/completed/stats` | 直近 7 日と 4 週の完了数、karma、連続達成 |
| 操作ログ | `/activities` | `date_from` と `date_to` で絞れる |
| プロジェクト | `/projects`、`/projects/archived` | 有効なものと archive 済みのもの |
| セクション | `/sections`、`/sections/archived` | archive 済みは `project_id` が必須 |
| Label | `/labels` | 個人の label |
| 共有 label | `/labels/shared` | 有効なタスクに付いた名前の一覧 |
| コメント | `/comments` | `task_id` か `project_id` のどちらか 1 つが必須 |
| リマインダー | `/reminders`、`/location_reminders` | 有効なもの |
| ユーザー | `/user` | 自分の設定と profile |
| Filter | `/sync` の `filters` | 一覧を返す GET の endpoint はない |

期間の `since` と `date_from` はその時刻を含み、`until` と `date_to` は含まない。

webhook、template、workspace、課金の endpoint は調べていない。

### タスク

未完了タスクと完了タスクは、同じ形の object で返る。

| 列 | 内容 |
|---|---|
| `id`、`project_id`、`section_id`、`parent_id` | タスクの ID と、属するプロジェクト、セクション、親タスク |
| `content`、`description` | タスク名と説明 |
| `labels` | label の名前の配列。ID ではない |
| `priority` | 1 (通常) から 4 (緊急)。数字が大きいほど優先度が高い |
| `due` | 期限の object。なければ `null` |
| `deadline` | `date` と `lang` の object。日付だけを持つ |
| `duration` | `amount` と `unit` の object |
| `checked`、`is_deleted` | 完了しているか、削除されているか |
| `added_at`、`updated_at`、`completed_at` | 作成、更新、完了の日時 |
| `completed_count` | 完了した回数。繰り返しの各回も数える |
| `postponed_count` | 期限の日付を変えた回数。前倒しも数え、繰り返しの完了による変更は数えない |
| `user_id`、`added_by_uid`、`assigned_by_uid`、`responsible_uid`、`completed_by_uid` | 所有者、作成者、割り当てた人、担当者、完了した人 |
| `child_order`、`order_key`、`day_order`、`is_collapsed` | 並び順と表示の状態 |
| `note_count` | 廃止予定。常に 0 |

### 期限の形式

`due.date` は文字列で、次の 3 つの形式がある。

| 種類 | `due.date` の例 | `due.timezone` | 意味 |
|---|---|---|---|
| 終日 | `2016-12-01` | `null` | 日付だけ |
| 時刻あり (floating) | `2016-12-01T12:00:00.000000` | `null` | ユーザーの timezone での時刻 |
| 時刻あり (timezone 固定) | `2016-12-06T13:00:00.000000Z` | `Europe/Madrid` など | UTC の時刻 |

時刻を付けたときの既定は floating である。
ユーザーの timezone は `/user` の `tz_info` にある。
繰り返しタスクでは `due.is_recurring` が `true` になり、`due.date` は今の回の日付である。
`due.string` には `every day` のような入力の表現が入る。

### 操作ログ

1 行が 1 つの出来事である。

| 列 | 内容 |
|---|---|
| `id` | 出来事の ID。定義では `null` がありうる |
| `event_date` | 起きた日時 |
| `object_type`、`object_id` | 対象の種類 (`project`、`item`、`note`、`section`) と ID |
| `event_type` | `added`、`updated`、`deleted`、`completed`、`uncompleted`、`archived`、`unarchived`、`shared`、`left`、`moved` |
| `parent_project_id`、`parent_item_id` | 属するプロジェクトと、コメントの付いたタスク |
| `initiator_id` | 操作した人。共有していない対象では `null` |
| `extra_data` | 出来事ごとに違う JSON。タスク名、変更の前後の期限、操作した client など |
| `extra_data_id` | `extra_data` の行の内部 ID |

`/activities` と `/sync` は旧い用語を使い、`item` はタスク、`note` はコメントを指す。
絞り込みは `object_event_types` に `["item:completed"]` のような形で渡す。

API docs では、タスクの更新のうち記録されるのは内容、説明、期限、担当者の変更とされている。
一方、`extra_data` の定義には優先度、deadline、所要時間の変更も載っており、記述が一致していない。

### 繰り返しタスクの完了

繰り返しタスクを完了すると、タスクは残ったまま次の回の日付に進む。
公式の help によると、この完了はプロジェクトの完了タスクの一覧には出ず、操作ログに 1 回ずつ記録される。
ただし、アプリの Today と Upcoming の画面、プロジェクトの calendar 表示には、完了した回も出る。

API でも `/tasks/completed/by_completion_date` に繰り返しの完了が出ず、`/activities` の `item:completed` で取れるという情報がある。
これは third-party (Pipedream の連携) の情報で、公式の API docs には記載が見当たらない。

この情報が正しければ、Beginner では、各回の完了日時を API から取れるのは直近 1 週間分だけになる。
回数だけであれば、タスクの `completed_count` に累計が入る。

### コメント

列は `id`、`content`、`posted_uid`、`posted_at`、`file_attachment`、`uids_to_notify`、`reactions`、`is_deleted` である。
`/comments` では、タスクかプロジェクトごとに 1 回以上の request が要る。
`/sync` では、`notes` (タスクのコメント) と `project_notes` (プロジェクトのコメント) でまとめて取れる。

### ユーザー

`/user` の応答には、email、氏名、アバターの URL が入る。
API の `token` や端末の token が含まれることもある。

## まとめて取る `/sync`

`POST /sync` は、`resource_types` に書いた種類のデータを 1 回の request で返す。
種類には `items`、`projects`、`sections`、`labels`、`notes`、`project_notes`、`filters`、`reminders`、`user`、`user_plan_limits`、`stats` などがある。

| `sync_token` | 返るデータ |
|---|---|
| `*` | 有効なデータのすべて (full sync) |
| 前回の応答の `sync_token` | 前回から変わったデータだけ (incremental sync) |

- full sync が返すのは有効なデータだけなので、過去の完了タスクは完了タスクの endpoint から取る。
- 大きな account では、full sync の内容が少し古いことがある。生成時刻は `full_sync_date_utc` で分かる。
- `commands` を渡すと書き込みになる。

## REST の GET と `/sync` の違い

| 観点 | REST の GET | `/sync` |
|---|---|---|
| 取り方 | 種類ごとに呼び、ページをめくる | 複数の種類を 1 回で取る |
| 差分の取得 | `/tasks` などに更新日時の絞り込みはない | `sync_token` で取れる。token の保存が要る |
| コメント | タスクかプロジェクトごとに呼ぶ | まとめて取れる |
| 完了タスク、操作ログ | 専用の endpoint がある | 取れない |
| Rate limit の数値 | 記載が見当たらない | 記載がある |

## dlt の対応

上の 2 つは repo の `.venv` にある dlt の code で、最後の 1 つは dlt の docs で確かめた。

- `dlt.sources.helpers.rest_client` に、Bearer 認証 (`BearerTokenAuth`) と、応答の JSON から cursor を読む `JSONResponseCursorPaginator` がある。
- dlt の HTTP client は、既定で 429 と 5xx を再試行し、`Retry-After` header に従う。JSON の `retry_after` は読まない。
- `merge` では、`hard_delete` の列で行の削除を伝えられる。

## 2019 年より前の操作ログの削除

Todoist は、2019-01-20 12:00 UTC より前の操作ログを、2027-01-31 以降に完全に削除する。
すべてのプランが対象で、削除後は戻せない。
残すには、2027-01-24 までに account のデータのコピーを Todoist に請求する。
タスク、完了タスク、コメントは削除されない。
2019-01-20 より前の操作ログがない account には影響しない。

## 未確認のこと

token を使って呼び出せば確かめられることを挙げる。

- 繰り返しタスクの完了が、完了タスクの endpoint と操作ログのそれぞれにどう出るか。
- Beginner で、7 日より前の `date_from` を `/activities` に渡したときに、error になるか、7 日分だけが返るか。
- Beginner で、過去の完了タスクをどこまで遡れるか。
- 操作ログの `id` が実際に `null` になることがあるか。
- 完了タスクの endpoint の `limit` の最大。
- `/sync` 以外の endpoint の rate limit。
- incremental sync で、削除や完了をしたタスクがどう返るか。

## 出典

公式の資料:

- [Todoist API v1](https://developer.todoist.com/api/v1/)
- [Usage limits in Todoist](https://www.todoist.com/help/articles/usage-limits-in-todoist-e5rcSY)
- [Pricing](https://www.todoist.com/pricing)
- [View Reporting in Todoist](https://www.todoist.com/help/articles/view-the-activity-log-in-todoist-oOra6D)
- [View completed tasks in Todoist](https://www.todoist.com/help/todoist/features/view-completed-tasks-in-todoist-J19h2s)
- [Complete a task with a recurring date](https://www.todoist.com/help/todoist/features/complete-a-task-with-a-recurring-date-dmI6SVqdP)
- [Deletion of Todoist activity history from before 2019](https://www.todoist.com/help/todoist/get-started/deletion-of-todoist-activity-history-from-before-2019-HsKlfHJ8f)

third-party の資料 (検索結果の要約だけを読んだ):

- [Pipedream の completed-task trigger](https://pipedream.com/apps/todoist/triggers/completed-task)
