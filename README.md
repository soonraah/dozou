# dozou

個人の data platform。
開発は Claude Code に任せ、人間は spec の承認と PR の review を行う。

## はじめに読むもの

- agent: [AGENTS.md](AGENTS.md)
- 戦略と判断の背景: [docs/strategies/](docs/strategies/)

## 新しい環境での setup

sandbox の外で、人間が 1 回だけ行う作業である。

1. asdf を install し、repo を clone する。
2. repo の root で `asdf install` を実行し、`.tool-versions` の tool を install する。
   uv と nodejs が要る。nodejs は ponytail (Claude Code の plugin) の hook が使い、ないと hook が失敗して ponytail が効かない。
3. `brew install betterleaks` を実行する。pre-commit の hook が commit ごとに secret を scan する。
   betterleaks は asdf と uv で固定できないので、brew の version を使う。
4. `uv sync` と `uv run pre-commit install` を実行する。
   sandbox は `.git/hooks` への書き込みを拒否するため、hook の install は agent にはできない。
5. `bash init.sh` が exit 0 で終わることを確かめる。

## Claude Code の sandbox

agent の Bash は sandbox の中で動き、認証情報と実データ (`~/.local/share/dozou/`、`tmp/data/`) を読めない。
設定は `.claude/settings.json` にある。

- download した CSV は `tmp/data/` に置く。`~/Downloads` など、ほかの directory に置いた file は agent から読める。
- sandbox の外で動く例外は `git fetch origin`、`git push`、`git push -u origin HEAD`、`gh pr`、`gh issue` である。
  git はこの 3 つの形だけで、ほかの引数を付けると sandbox の中で動いて失敗する。
  `cd ... &&`、redirect、heredoc、`$(...)` を付けると例外にならず、失敗する。
  PR の本文は file に書き、`--body-file` で渡す。
- MCP server、hook、plugin は sandbox の外で動く。新しく足すときは、読めるものと送り先を確かめる。
- 設定は人間が変える。変えた後は Claude Code を再起動する。

## MoneyForward の取り込み

人間が自分の terminal で行う作業である。agent は実データと取り込み先を読まない。

1. MoneyForward ME から、家計簿 (`収入・支出詳細_YYYY-MM-01_YYYY-MM-DD.csv`) と資産推移 (`資産推移月次.csv`) の CSV を download し、1 つの directory に置く。
   - この directory には、この 2 種類の CSV 以外の `.csv` を置かない。知らない名前の file があると、run は何も load せずに失敗する。
   - 家計簿は 1 か月につき 1 file にする。同じ月を download し直すと、browser が `... (1).csv` という名前で保存し、run が失敗する。古い file を消し、新しい file を元の名前に変える。
2. repo の root で、その directory を `SOURCES__MONEY_FORWARD__BUCKET_URL` に `file://` の URL で指定して、pipeline を実行する。root 以外で実行すると、`.dlt/config.toml` (telemetry の停止) が読まれない。

   ```bash
   SOURCES__MONEY_FORWARD__BUCKET_URL="file://$HOME/path/to/exports" uv run python ingestion/money_forward.py
   ```

   毎回、directory の全 file を読み直す。取り込みは冪等なので、古い月の file を残したままでよい。
3. 取り込み先は `~/.local/share/dozou/` (`dozou.sqlite` と `dozou.files/`) である。`DOZOU_LAKE_DIR` で変えられる。素の DuckDB からは次のように開ける。

   ```sql
   ATTACH 'ducklake:sqlite:<home>/.local/share/dozou/dozou.sqlite' AS dozou;
   SELECT count(*) FROM dozou.brz_money_forward.transactions;
   ```

## Todoist の取り込み

人間が自分の terminal で、repo の root で行う作業である。agent は API の token と、取得したデータを読まない。

1. 初回は、2026-01-01 から昨日までの分を取得し、bronze に load する。token は 1Password から渡し、file や shell の履歴に平文を残さない。

   ```bash
   TODOIST_API_TOKEN="op://<vault>/<item>/<field>" op run -- uv run python -m ingestion.todoist --from 2026-01-01 --to <昨日の日付>
   ```

2. 以後は毎日、日付を省略して実行する。昨日 (日本時間) の分を取得して load する。

   ```bash
   TODOIST_API_TOKEN="op://<vault>/<item>/<field>" op run -- uv run python -m ingestion.todoist
   ```

3. 抜けた日は、`--date 2026-12-12` か `--from` と `--to` で指定して実行し直す。
   - 操作ログは、7 日を過ぎると取れなくなる。取れなかった日は、最後に表示される。
   - 未完了タスクやプロジェクトなどの状態は、その時点のものしか取れないので、実行しなかった日の分は埋まらない。
4. 応答は `~/.local/share/dozou/raw/todoist/` に残る。取り直せないデータを含むので、消さない。この directory と lake は backup の対象である。
   取得が途中で失敗すると、止まった日付 (`stopped at ...`) が表示される。新しい日から順に取るので、それより後の日は保存済みだが、まだ load されていない。次の順に続ける。
   1. 止まった日付を `--to` に指定し、残りの期間で `fetch` を実行する。
   2. 最初に指定した期間の全体で `load` を実行する。
5. load が失敗したら、原因を直し、同じ日付を指定して load だけを実行し直す。API は呼ばず、token も要らない。同じ日付で何度実行しても、行は重複しない。

   ```bash
   uv run python -m ingestion.todoist load --date 2026-12-12
   ```

   `fetch` を付けると、取得だけを行う。
6. 取り込み先は MoneyForward と同じ lake の `brz_todoist` である。「key ... is not loaded」と表示されたら、API に新しい列が増えている。値は raw file に残っているので、`COLUMNS` に足してから load し直せる。

## dbt

dbt project は `transformation/` にある。
取り込みと同じく、lake は `DOZOU_LAKE_DIR` で選び、未設定なら `~/.local/share/dozou/` を使う。
実データの lake に対しては、人間が repo の root で次を実行する。

```bash
uv run dbt debug --project-dir transformation --profiles-dir transformation
```

取り込み (`uv run python ingestion/money_forward.py`) の後に、MoneyForward の silver (`slv_money_forward`) と gold (`gld_finance`) の model を次で build する。

```bash
uv run dbt build --select silver.money_forward gold.finance --project-dir transformation --profiles-dir transformation
```

Todoist の取り込みの後は、silver (`slv_todoist`) と gold (`gld_productivity`) の model を次で build する。silver は view なので取り込みのたびに作り直す必要はないが、gold は table なので取り込みのたびに build する。

```bash
uv run dbt build --select silver.todoist gold.productivity --project-dir transformation --profiles-dir transformation
```

gold の table は、build のたびに silver から作り直す。
過去の月の CSV を export し直して取り込んだときも、この command を実行すれば gold に反映される。
この command は unit test も実行する。unit test は mock の行で動き、親の bronze が lake にあれば足りる。

### unit test

dbt の unit test は、model と同じ directory の `_<単位>__unit_tests.yml` に置く。`<単位>` は silver では source、gold 以降では domain である (例: `models/silver/money_forward/_money_forward__unit_tests.yml`、`models/gold/finance/_finance__unit_tests.yml`)。
名前は `<model>__<振る舞い>` とし、入力と期待値は inline の `dict` 形式で、確かめる列だけを書く。

unit test は、対象の model の親が lake にあることを求める。
silver の model の親は bronze なので、`bash init.sh` の step 6 は、`tmp/` の下に使い捨ての lake を作り、fixture (`tests/fixtures/` の MoneyForward の CSV と Todoist の応答) を bronze に取り込み、model を 0 行で作ってから unit test を実行し、終わったら lake を消す。
fixture の取り込みは `tests/transformation/load_fixture_bronze.py` が行う。lake を作業 directory にして dlt を実行するので、repo の `.dlt/` は読まない (`~/.dlt/` は読む)。
unit test だけを実行するときは、repo の root で次の block をまとめて実行する。
lake は必ず `tmp/` の下に向け、実データの lake では実行しない。
block は subshell なので、`DOZOU_LAKE_DIR` は手元の shell に残らず、dbt が失敗しても lake は消える。

```bash
(
  export DOZOU_LAKE_DIR="$PWD/tmp/dbt-unit-lake"
  trap 'rm -rf "$DOZOU_LAKE_DIR"' EXIT
  mkdir -p "$DOZOU_LAKE_DIR"
  uv run python tests/transformation/load_fixture_bronze.py "$DOZOU_LAKE_DIR" &&
  uv run dbt run --empty --project-dir transformation --profiles-dir transformation &&
    uv run dbt test --select test_type:unit --project-dir transformation --profiles-dir transformation
)
```

### YAML

dbt の YAML (`_<単位>__models.yml` と `_<source>__sources.yml`) には、すべての column を `data_type` と一緒に載せる。
silver と gold の model と column には、description が必須である (`docs/references/data-modeling.md`)。
column と `data_type` は dbt-osmosis で model から写すので、手では書かない。
macro の description は、SQL の comment ではなく `transformation/macros/_macros.yml` に書く ([macro properties](https://docs.getdbt.com/reference/macro-properties))。

model の column を変えたら、repo の root で次を実行し、YAML に column を足してから、新しい column の description を書く。

```bash
bash transformation/scripts/dbt_yaml.sh apply
```

pre-commit の hook (`dbt-yaml`) は、同じ script を `check` で実行する。
YAML の column と `data_type` が model と食い違うとき、silver と gold の description が空のときに commit を止める。
hook は `transformation/`、`ingestion/`、`tests/fixtures/`、fixture を取り込む code (`tests/transformation/load_fixture_bronze.py`、`tests/ingestion/money_forward_helpers.py`)、依存 (`pyproject.toml`、`uv.lock`) が変わった commit だけで動く。依存を含めるのは、dbt や dbt-osmosis の version で `data_type` の表記や書式が変わり得るためである。
dbt-osmosis は column を lake から読むので、script は `tmp/` の下に使い捨ての lake を作り、fixture の bronze を取り込み、model を 0 行で作ってから実行し、終わったら lake を消す。
実データの lake は開かない。
source の column は fixture から取り込んだ bronze で決まる。
YAML の書式 (折り返し、key の並び) は dbt-osmosis が書き出したものを正とする。

### SQLFluff

pre-commit の hook (`sqlfluff`) は、`transformation/models/` の SQL を SQLFluff で lint する。
設定は repo の root の `.sqlfluff` にあり、予約語、関数名、識別子、literal、型名を小文字に揃え、1 行を 120 文字までにする。
hook は lint だけで、file は書き換えない。
model のほか、`.sqlfluff`、依存 (`pyproject.toml`、`uv.lock`)、lint の script が変わった commit でも動き、毎回すべての model を lint する。
手で lint するとき、直すときは、repo の root で次を実行する。

```bash
bash transformation/scripts/sqlfluff.sh lint transformation/models
```

```bash
bash transformation/scripts/sqlfluff.sh fix transformation/models
```

SQLFluff は dbt templater (`sqlfluff-templater-dbt`) で model を compile してから lint する。
compile は dbt の profile で lake を ATTACH するので、script は `tmp/` の下に使い捨ての lake を作って lint し、終わったら消す。
実データの lake は開かない。
script を通さずに `uv run sqlfluff` を実行すると (editor の SQLFluff の連携も同じ)、`DOZOU_LAKE_DIR` が未設定なら実データの lake を ATTACH するので、必ず script を使う。
`transformation/macros/` の macro は、dbt templater が lint しない。

dbt-osmosis は、main の `.venv` ではなく `.venv-yaml` で動く (`pyproject.toml` の `yaml` group)。
dbt-osmosis の依存の dbt-core-interface も `dbt` という名前の templater を登録し、同じ環境にあると `sqlfluff-templater-dbt` と入れ替わるためである。
`.venv-yaml` は `transformation/scripts/dbt_yaml.sh` が `uv run` で作るので、手で用意しなくてよい。
`uv run --group yaml` のように、main の `.venv` に `yaml` group を入れない。
入れてしまったときは、`uv sync --frozen` で main の `.venv` から外す。

## 進め方

- feature の状態と完了の証拠は [feature_list.json](feature_list.json) にある。
- session ごとの作業と人間の介入の記録は [claude-progress.md](claude-progress.md) にある。
