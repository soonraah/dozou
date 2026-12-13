# Todoist のデータを bronze に取り込む設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-13) |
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
- 日付を指定して実行でき、同じ日付で何度実行しても行が重複しない。
- 取得か検証に失敗したら、どの table にも load しない。
- load の完成を待たずに、取得だけを先に使い始められる。

次のものは対象にしない。

- 定期実行と、そのための S3、IAM、GitHub Actions の workflow。それまでは、本人が手元で毎日実行する。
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

実行の単位は、本人の想定に合わせて日付にする (同日)。
1 日が終わった後に、その日の分を処理する。後で作る dbt も日付を指定して実行する想定である。
最初の案は、操作ログを期間なしで、完了タスクを毎回直近 30 日分取り直す形だった。
これは実行の間隔が空くことへの余裕だったが、抜けた日付を指定して実行し直せば済むので、やめる。

## 設計

### 流れ

```text
fetch: Todoist API → 対象日ごとの raw file + 取得した日の raw file
load:  対象日の raw file → 検証と型の変換 → DuckLake (dozou.brz_todoist)
```

対象日は、`Asia/Tokyo` の 1 日 (0 時から翌日の 0 時まで) である。
実行する環境の timezone に頼ると、GitHub Actions (UTC) に移したときに日付がずれるので、timezone は code の定数にする。

データは、過去の日付を指定して取れるかで 2 種類に分かれる。

| 種類 | データ | 日付の意味 |
|---|---|---|
| 出来事 | 操作ログ、完了タスク | 対象日に起きた分を取る |
| 状態 | 未完了タスク、プロジェクト、セクション、label、統計 | API は今の状態だけを返す。取得した日を `snapshot_date` とする |

12/13 の朝に対象日 12/12 で実行すると、出来事は 12/12 の分、状態は `snapshot_date` が 12/13 の行になる。
12/13 の行は、12/12 の終わりの状態とみなせる。
状態に過去の日付を付けないのは、今の状態をその日の状態として記録しないためである。

状態は、対象日に昨日が含まれるときだけ取る。
こうすると、対象日 D に対応する状態は、いつも `snapshot_date` が D の翌日の行になる。
過去の日付を実行し直しても、状態の table は変わらない。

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

どの command も、対象日を次のように指定する。

| 指定 | 対象日 |
|---|---|
| なし | 昨日 |
| `--date 2026-12-12` | その 1 日 |
| `--from 2026-01-01 --to 2026-12-12` | 両端を含む期間。初回と、抜けた日の穴埋めに使う |

今日以降の日付は、1 日が終わっていないので error にする。
`--from` が `--to` より後のときと、`--date` を `--from`、`--to` と併用したときも error にする。

初回は、2026-01-01 から昨日までを指定する。それより前のデータは要らない (本人が決定、2026-12-13)。

`ingestion` を package として import するので、file の path ではなく `-m` で実行する。

### fetch

dlt の `rest_client` を使い、次の endpoint を GET で順に呼ぶ。

| 種類 | raw の key | Endpoint | parameter |
|---|---|---|---|
| 出来事 | `activities` | `/activities` | `date_from`、`date_to` |
| 出来事 | `completed_tasks` | `/tasks/completed/by_completion_date` | `since`、`until` |
| 状態 | `stats` | `/tasks/completed/stats` | なし |
| 状態 | `tasks` | `/tasks` | なし |
| 状態 | `projects` | `/projects` | なし |
| 状態 | `projects_archived` | `/projects/archived` | なし |
| 状態 | `sections` | `/sections` | なし |
| 状態 | `labels` | `/labels` | なし |

出来事は、対象日ごとに、その日の 0 時から翌日の 0 時までを指定して取る。
どちらの endpoint も、開始を含み、終了を含まない。
対象日が複数あるときは、新しい日から順に取る。
初回の request は、完了タスクだけで約 350 回になる。

一覧の endpoint は `limit=200` で、`next_cursor` がなくなるまでめくる。
429 と 5xx は dlt の HTTP client の既定の再試行に任せる。
JSON の `retry_after` は読まない。

#### 取れない日の操作ログ

Beginner では、直近 7 日より前の操作ログは 403 (`PREMIUM_ONLY`) になる。
そこで次のように扱う。

- 対象日の 0 時が、取得時刻の 7 日前より古ければ、操作ログを request しない。
- request して 403 の `PREMIUM_ONLY` が返ったら、その日の操作ログは取れないものとして続ける。ただし対象日が昨日のときは失敗させる。
- 取れなかった日は、raw file の `activities` を `null` にし、日付を stderr に出す。

ほかの 403 は、取得の失敗として扱う。

#### 落とす値

次の値は、raw file に書く前に落とす。

- 統計の `goals.user` と `project_colors`
- プロジェクトの `public_key`

それ以外は、応答のまま残す。

### raw file

| 種類 | path | 単位 |
|---|---|---|
| 出来事 | `events/<対象日>/<取得時刻>.json` | 対象日ごとに 1 file |
| 状態 | `snapshots/<取得した日>/<取得時刻>.json` | 取得ごとに 1 file |

- 取得時刻は fetch を始めた時刻の UTC である (`events/2026-12-12/20261212T210000Z.json`)。取得した日は、同じ時刻を `Asia/Tokyo` に直した日付である。
- 中身は、取得時刻 (`fetched_at`)、path と同じ日付 (`date`)、raw の key ごとの応答のページの配列 (`responses`) である。
- 1 つの file に入る応答がすべて取れてから、一時 file に書いて rename する。途中で失敗した file は残さない。
- 途中で失敗しても、それまでに書けた file は残す。file ごとに完結しているので、残りの日付を指定して実行し直せばよい。
- 同じ名前の file があれば、上書きせずに失敗する。
- file は本人だけが読める権限 (0600) にする。

選択肢を示したときの図では、endpoint ごとに file を分けていた。
まとめて 1 file にすると、取得が途中までのデータを load する心配がなく、S3 に移っても 1 回の書き込みで済むので、こちらに変える。

raw file は消さない。
7 日より前の操作ログと過去の日の状態は、ほかに原本がないためである。

### load

対象日の raw file だけを読む。

1. 対象日ごとに `events/<対象日>/` と `snapshots/<対象日の翌日>/` の file を読み、行に変換する。検証の誤りがあれば、dlt を動かす前に例外を出す。
2. 同じ日付の file が複数あるときは、次のようにまとめる。
   - 出来事: すべての file の行を合わせ、key が同じ行は取得時刻が最も新しいものを使う。7 日を過ぎてから取り直した file には操作ログがないので、最新の file だけを使うと操作ログが load されないためである。
   - 状態: 取得時刻が最も新しい file の行だけを使う。
3. dlt で 1 回の run として load する。

対象日の `events/` に file がなければ失敗させる。
`snapshots/` に file がない日は、load する状態がないだけなので、失敗させずに日付を表示する。

終わったら table ごとの行数を表示する。
dlt は行のない table を作らないので、1 件もない種類 (label など) は、MoneyForward と同じく「no table yet」と表示する。

前回の load が途中で失敗していると、dlt の `pipeline.run` は残った package だけを load し、渡したデータを無視して終わる (dlt 1.32.0 の code で確かめた)。
そこで、run の前に残った package を捨てる。
失敗した日の raw file は残っているので、その日付を指定して `load` を実行し直せばよい。

### 検証

次の場合は run 全体を失敗させる。

- raw file が JSON として読めない、`responses` にその種類の key がない、ページに行の配列がない。
- 操作ログの `event_date` か完了タスクの `completed_at` が、対象日の外にある。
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
| `completed_tasks` | タスクの完了 | `id`、`completed_at` | なし |
| `productivity_stats` | 日 | `snapshot_date` | なし |
| `tasks` | 日ごとの未完了タスク | `snapshot_date`、`id` | `snapshot_date` |
| `projects` | 日ごとのプロジェクト | `snapshot_date`、`id` | `snapshot_date` |
| `sections` | 日ごとのセクション | `snapshot_date`、`id` | `snapshot_date` |
| `labels` | 日ごとの label | `snapshot_date`、`id` | `snapshot_date` |

`snapshot_date` は、状態を取得した日 (`Asia/Tokyo`) である。

毎日の状態の 4 つの table は、同じ日に 2 回取得したら、後の取得だけを残す。
`merge_key` で日付ごと入れ替えるので、2 回の間に完了したタスクは、その日の行から消える。
この動作と JSON の列は、`ducklake` destination の spike で確かめた。

`completed_tasks` の key に `completed_at` を含めるのは、完了を取り消して別の日にもう一度完了したタスクがあるためである。
`id` だけにすると、古い日付を load し直したときに、新しい完了の行が古い内容に戻ってしまう。

`projects` には、有効なものと archive 済みのものを入れ、`is_archived` で区別する。
両方の応答に同じ `id` があれば、archive 済みの方を使う。

#### 列

列名は API の key のままにする。
入れ子の値は、子の table に分けず、JSON の列 1 つにする。
子の table に分けると、出来事ごとに形の違う `extra_data` で列と table が増え続けるためである。

すべての table に `_source_file_name` (raw file の置き場所からの相対 path、text) を足す。
状態の 5 つの table には `snapshot_date` (date) も足す。
日時の文字列は timestamp (UTC) にする。
`due` の中の日時は、形式が 3 つあるので JSON のまま残す。

| table | 型 | 列 |
|---|---|---|
| `activities` | timestamp | `event_date` |
| | text | `id`、`extra_data_id`、`object_type`、`object_id`、`event_type`、`parent_project_id`、`parent_item_id`、`initiator_id` |
| | JSON | `extra_data` |
| `tasks`、`completed_tasks` | text | `id`、`user_id`、`project_id`、`section_id`、`parent_id`、`added_by_uid`、`assigned_by_uid`、`responsible_uid`、`completed_by_uid`、`content`、`description`、`order_key` |
| | bigint | `priority`、`child_order`、`day_order`、`note_count`、`completed_count`、`postponed_count` |
| | bool | `checked`、`is_deleted`、`is_collapsed` |
| | timestamp | `added_at`、`updated_at`、`completed_at` |
| | JSON | `labels`、`due`、`deadline`、`duration` |
| `projects` | text | `id`、`name`、`description`、`color`、`icon`、`parent_id`、`creator_uid`、`role`、`view_style`、`order_key`、`default_order_key` |
| | bigint | `child_order`、`default_order` |
| | bool | `is_archived`、`is_deleted`、`is_favorite`、`is_frozen`、`is_shared`、`is_collapsed`、`inbox_project`、`can_assign_tasks`、`can_comment`、`public_access` |
| | timestamp | `created_at`、`updated_at` |
| | JSON | `access` |
| `sections` | text | `id`、`user_id`、`project_id`、`name`、`description`、`order_key` |
| | bigint | `section_order` |
| | bool | `is_archived`、`is_deleted`、`is_collapsed` |
| | timestamp | `added_at`、`updated_at`、`archived_at` |
| `labels` | text | `id`、`name`、`color`、`order_key` |
| | bigint | `order` |
| | bool | `is_favorite` |
| `productivity_stats` | bigint | `completed_count` |
| | double | `karma`、`karma_last_update` |
| | text | `karma_trend` |
| | JSON | `days_items`、`week_items`、`karma_graph_data`、`karma_update_reasons`、`goals` |

`activities` の `id` は、64 bit に収まらない整数で返るので text にする (実測)。

列は、公式 docs の OpenAPI 定義 (2026-12-13 に取得) から取った。
`labels.order` と `projects.public_access` は、実際の応答にあったので後から足した。
workspace のプロジェクトだけにある列は、個人の account では出ないので入れない。

### 受け入れる制約

- 完了を取り消したタスクは、取り消す前に取得していれば `completed_tasks` に残る。完了数は操作ログから数えるので、影響しない。
- 出来事は、対象日の終わった後に 1 回だけ取る。offline の端末で完了した分などが後から Todoist に届き、過去の日時で記録されるなら、その分は抜ける。実際にそうなるかは確かめていない。気付いたら、その日付を実行し直す。
- 操作ログは、抜けた日を 7 日以内に実行し直さないと取れない。7 日の境にかかる日は、残っている部分も取らない。
- 実行しなかった日の状態は、後から取れない。
- 同じ日の 2 回目の取得で、ある種類が 1 件もなくなると、1 回目の行がその日に残る。`merge` は、load する行がない日付を消さないためである。
- 操作ログにはコメントの出来事も含まれ、`extra_data` にコメントの本文が入りうる。Issue は「全種類の出来事を取る」と「コメントは取り込まない」の両方を決めている。後者は `/comments` を呼ばないことと解釈し、出来事は絞らない。
- 複数の table への load が途中で失敗すると、一部の table だけが新しい状態になりうる。同じ日付の `load` を再実行すればそろう。
- ページをめくる間に Todoist の側で変更があると、行が重複したり抜けたりしうる。重複は load でまとめる。抜けた行は検知しない。

### 実装の順序

操作ログが古い方から取れなくなるので、fetch を先に完成させる。
fetch ができた時点で、本人がこの branch で `fetch --from 2026-01-01 --to <昨日>` を実行し、以後は毎日 `fetch` を実行して保存を始める。
load はその後に作り、保存した分を期間の指定で load する。

### test

- HTTP は mock し、架空の応答を返す。dlt、DuckDB、DuckLake は `tmp_path` に本物を作る。
- 架空の応答は `tests/fixtures/todoist/` に置く。
- test の書き方は `.claude/rules/pytest.md` に従う。

### 文書

README.md に「Todoist の取り込み」を足し、次を書く。

- 初回と毎日の command、日付の指定。token は `op run` で渡す。
- 定期実行ができるまでは毎日実行すること。操作ログは、抜けた日を 7 日以内に実行し直せば埋まるが、状態は埋まらないこと。
- raw file と lake は backup の対象であり、raw file を消さないこと。

`docs/references/api/todoist.md` の「取り込む範囲」の表を、操作ログと完了タスクを対象日ごとに取る形に直す。

AGENTS.md の構成の表は、top-level の directory が増えないので変えない。

## 完了基準

次のすべてを、実行した command と結果で示す。

1. `bash init.sh` が exit 0 で終わる (pytest を含む)。
2. pytest で、架空の応答に対して fetch が次を満たす。
   1. 出来事を対象日ごと、状態を取得ごとの raw file に、複数のページをすべて含めて保存する。
   2. 途中の endpoint が失敗すると、その file を残さずに失敗する。先に書けた file は残る。
   3. 落とすと決めた 3 つの値が raw file にない。
   4. 指定がなければ昨日、`--date` ならその日、`--from` と `--to` なら両端を含む各日を、`Asia/Tokyo` の 0 時から翌日の 0 時までの範囲で request する。UTC では日付が違う時刻に実行しても変わらない。
   5. 今日以降の日付と、矛盾する指定を、request の前に拒否する。
   6. 対象日に昨日が含まれるときだけ、状態を取る。
   7. 7 日より前の日は操作ログを request せず、完了タスクだけを保存し、日付を stderr に出す。昨日の操作ログが 403 なら失敗する。
   8. 401 で失敗したとき、token が例外の message、stdout、stderr、log に出ない。
3. pytest で、架空の raw file に対して load が次を満たす。
   1. 7 つの table が、上の表の列名と型で作られる。値がすべて `null` の列も作られる。
   2. 同じ日付で 2 回 load しても、業務の列の行数と値が変わらない。
   3. 指定した日付の raw file だけを load し、ほかの日の行は変わらない。期間を指定した結果は、1 日ずつ load した結果と一致する。
   4. 同じ日の 2 つ目の状態の file を足すと、その日の行が後の取得と一致する。
   5. 同じ対象日の 2 つ目の出来事の file を足しても行は重複せず、新しい取得の値になる。2 つ目の `activities` が `null` でも、1 つ目の操作ログは残る。
   6. 別の日にもう一度完了したタスクは 2 行になり、古い日付を load し直しても新しい完了の行は変わらない。
   7. 検証の失敗 (操作ログの `id` が `null`、型が違う、key がない、JSON として読めない、日時が対象日の外) で run が失敗し、どの table も変わらない。message にタスク名が出ない。
   8. 知らない key があっても load は成功し、key の名前が stderr に出て、値は出ない。
   9. 前の load の package が残っていても、次の load は指定した日付の行を load する。
   10. 対象日の出来事の file がないと失敗する。
4. pytest で、fetch に失敗したら load が動かないことを確かめる。
5. README.md と todoist.md に上の内容がある。
6. 本人が実際の API で 2026-01-01 から昨日までを実行し、次を確かめる (人間が確認)。
   1. 7 つの table の行数 (1 件もない種類は「no table yet」) が表示され、知らない key の警告がないか、あれば内容を agent に伝える。
   2. 同じ日にもう一度、日付の指定なしで実行し、`productivity_stats` の行数が増えず、`activities` と `completed_tasks` の行数が減らない。

## 未確定のこと

- 操作ログの `id` が、長い期間でも `null` にならず重複しないか。

次の 2 つは、2026-12-13 の本人の実行で確かめた。

- `/activities` は、直近 7 日の中の 1 日を `date_from` と `date_to` で指定しても Beginner で返る。
- 2026-01-01 からの取得 (約 350 回の request) は、rate limit で止まらなかった。

## builder に任せること

- module の中の分け方、関数名、message の文面。
- HTTP の mock の方法。
- 残った package の捨て方 (`abort_packages` を使うか、working directory を run ごとに作るか)。基準 3.9 を満たせばよい。
