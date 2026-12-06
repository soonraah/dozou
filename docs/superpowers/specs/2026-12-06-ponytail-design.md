# ponytail を導入する設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-06) |
| 作成日 | 2026-12-06 |
| 規模 | 小さな変更 (1 branch) |
| feature | `ponytail` |
| 関連文書 | [Issue #25](https://github.com/soonraah/dozou/issues/25) / [ponytail](https://github.com/DietrichGebert/ponytail) |

## 目的

AI agent は、複雑な処理や script を作りがちである (Issue #25)。
ponytail は、「書かずに済むものは書かない」という方向に agent を寄せる Claude Code の plugin である。
これを project に入れ、実装のときは常駐の mode で、review のときは `/ponytail-review` で効かせる。

## 目標と非目標

目標は次のとおりである。

- project の設定で ponytail の marketplace と plugin を有効にし、marketplace を自動更新にする。
- 既存の `dbt-agent-marketplace` も自動更新にする (本人の指示、2026-12-06)。
- 常駐の mode を既定の `full` のまま使う (本人の判断、2026-12-06)。
- superpowers の flow の最後に行う branch 全体の review で、`/ponytail-review` も実行する規則を `AGENTS.md` に書く。

次のものは対象にしない。

- repo 全体への `/ponytail-audit` と、その指摘の修正。1 session で扱う feature は 1 つなので、次の feature `ponytail-audit` として `feature_list.json` に `not-started` で登録する (私の提案、本人が了承)。
- task ごとの review への `/ponytail-review` の追加 (案 B)。
- ponytail の band と board の設定。既定 (band を表示し、`~/.config/ponytail/band/` に記録する) のままにする。

反目標は次のとおりである。

- superpowers の review を ponytail の review で置き換える。2 つは並べて行う。
- ponytail の指摘に合わせるために、test、pre-commit の check、spec の完了基準を人間に断らずに削る。

## Approaches

`/ponytail-review` を superpowers の flow のどこに入れるかで 3 案を比べた。

- **A. branch 全体の review に足す (採用)**: superpowers の flow の最後の branch 全体の review と同じ時点で、branch を対象に `/ponytail-review` を実行する。規則を `AGENTS.md` に書くだけで済み、追加の費用は feature ごとに 1 回である。常駐の mode が書く時点で効くので、役割が重ならない。
- B. task ごとの review にも足す: 早い段階で止められるが、review の回数と token が task の数だけ増える。早く止める役は常駐の mode がかなり担う。
- C. project の skill で 2 つの review をまとめる: 手順は 1 か所に集まるが、規則で済むことに仕組みを足すことになり、ponytail の考え方とも合わない。

本人が A を選んだ (2026-12-06)。

## 設計

### 設定 (`.claude/settings.json`)

- `extraKnownMarketplaces` に `ponytail` (`source: github`、`repo: DietrichGebert/ponytail`) を足し、`autoUpdate: true` を付ける。
- 既存の `dbt-agent-marketplace` にも `autoUpdate: true` を付ける。
- `enabledPlugins` に `ponytail@ponytail: true` を足す。
- superpowers と dbt と同じく project の設定に置いて commit する (私の判断)。`settings.local.json` の `my-claude-plugins` と同じ書き方にする。

### review の規則 (`AGENTS.md`)

「作業の進め方」に次の規則を足す。書き方の細部は builder に任せる。

- superpowers の flow で branch 全体の review をするときは、同じ時点で `/ponytail-review` を branch を対象に実行する。
- 指摘は次のように扱う。
  - Must fix: 直す。
  - Should fix: 直すか見送るかを判断し、見送るときは理由を `claude-progress.md` に書く。
  - Nice to have: `claude-progress.md` に記録する。
- 指摘を直すときも、「作業の進め方」の他の規則 (test、check、完了基準を人間に断らずに変えない) を優先する。

AGENTS.md のプロジェクト構成の表の `.claude/settings.json` の行に、plugin の `ponytail@ponytail` (常駐の mode と `/ponytail-review`) を足す。

### feature list

- `ponytail` を `in-progress` で追加する。
- `ponytail-audit` (repo 全体に `/ponytail-audit` をかけ、指摘を直す) を `not-started` で追加する。

## 完了基準

1. `bash init.sh` が exit 0 で終わる。
2. `.claude/settings.json` で、`ponytail` の marketplace が `DietrichGebert/ponytail` を指して `autoUpdate: true` を持ち、`ponytail@ponytail` が有効である。`dbt-agent-marketplace` も `autoUpdate: true` を持つ (`jq`)。
3. この repo で新しい session を始めると、ponytail が `full` の mode で起動したことが表示され、`/ponytail-review` が使える (人間が確かめる)。
4. `AGENTS.md` に、branch 全体の review で `/ponytail-review` も実行する規則と指摘の扱いが書かれ、プロジェクト構成の表に ponytail が載っている。pymarkdown が通る。
5. この feature 自身の branch 全体の review で `/ponytail-review` を実行し、その指摘を規則のとおりに扱った記録が `claude-progress.md` にある。
6. `feature_list.json` に `ponytail-audit` が `not-started` で載っている。
