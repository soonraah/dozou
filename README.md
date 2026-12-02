# dozou

個人の data platform。
開発は Claude Code に任せ、人間は spec の承認と PR の review を行う。

## はじめに読むもの

- agent: [AGENTS.md](AGENTS.md)
- 戦略と判断の背景: [docs/strategies/](docs/strategies/)

## 新しい環境での setup

sandbox の外で、人間が 1 回だけ行う作業である。

1. uv を install する。
2. repo を clone し、`uv sync` と `uv run pre-commit install` を実行する。
   sandbox は `.git/hooks` への書き込みを拒否するため、hook の install は agent にはできない。
3. `bash init.sh` が exit 0 で終わることを確かめる。

## MoneyForward の取り込み

人間が自分の terminal で行う作業である。agent は実データと取り込み先を読まない。

1. MoneyForward ME から、家計簿 (`収入・支出詳細_YYYY-MM-01_YYYY-MM-DD.csv`) と資産推移 (`資産推移月次.csv`) の CSV を download し、1 つの directory に置く。家計簿は 1 か月につき 1 file にし、同じ月を download し直したら古い file を消す。
2. その directory を `SOURCES__MONEY_FORWARD__BUCKET_URL` に `file://` の URL で指定して、pipeline を実行する。

   ```bash
   SOURCES__MONEY_FORWARD__BUCKET_URL="file://$HOME/path/to/exports" uv run python pipelines/money_forward.py
   ```

   毎回、directory の全 file を読み直す。取り込みは冪等なので、古い月の file を残したままでよい。
3. 取り込み先は `~/.local/share/dozou/` (`dozou.sqlite` と `dozou.files/`) である。`DOZOU_LAKE_DIR` で変えられる。素の DuckDB からは次のように開ける。

   ```sql
   ATTACH 'ducklake:sqlite:<home>/.local/share/dozou/dozou.sqlite' AS dozou;
   SELECT count(*) FROM dozou.brz_money_forward.transactions;
   ```

## 進め方

- feature の状態と完了の証拠は [feature_list.json](feature_list.json) にある。
- session ごとの作業と人間の介入の記録は [claude-progress.md](claude-progress.md) にある。
