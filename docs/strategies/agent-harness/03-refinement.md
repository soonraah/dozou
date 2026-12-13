# 洗練: agent-harness

| 項目 | 内容 |
|---|---|
| 戦略名 | agent-harness |
| ステータス | 戦略テスト中 |
| 作成日 | 2026-11-26 |
| 最終更新日 | 2026-12-13 |
| 質問の窓口 | 本人 |

## 洗練の要約

解決策の当ては「1 つの機能を、spec の作成から PR 作成まで人間の介入なしで通せる」状態である。
当面は人間が spec の承認だけを行い、最終的には spec の作成も agent に任せることを目指す。
この当てが成り立つかを、今ある最小構成で実際の機能を通す戦略テストで確かめる。
検証する論点は、介入なしで通せるか (L2)、部分的な DoD でも完了を判定できるか (L1)、環境依存や運用作業を増やさないか (L5) の 3 つである。
テストは 2026-11-30 頃に始め、2027-01-04 に中間見直し、上限は 2027-03-31 とする。
現時点ではテスト結果がなく、すべての論点は未検証である。

## 洗練の対象

### 検証した論点

| 論点 | なぜここが「てこ」なのか | 検証の結果 |
|---|---|---|
| L2: 人間の介入なしに spec から PR まで通せるか。止まるとすれば permission の確認、判断の依頼、品質不足のどれか | 解決策の当てそのものである。dozou では agent が止まった・失敗した記録が無く、業務の観察を当てはめているにすぎない | 未検証 |
| L1: DoD や E2E が一部にしか無くても、agent が完了を判定できるか | 診断の中心課題であり、業務でのやり直しの主因 (完了基準が伝わらない) と同じ根を持つ | 未検証 |
| L5: harness が Mac 環境への依存や人手の定期運用作業を増やさないか | 条件 3 (repo とわずかな手作業で再現できる) と条件 4 (運用は月 1 時間以内) が崩れると、戦略が運用予算を超える | 未検証 |

### 対象にしなかったもの

| 論点 | 理由 |
|---|---|
| L3: harness に時間をかけても戦略テストは止まらない | 戦略テストの期限を 2027-03-31 まで延ばせることになり、制約が緩んだ。進み具合は 2027-01-04 の中間見直しで確認する |
| L4: 作業を小さく区切れば文脈を失わない | 探究の事例 A が強く支持している。dozou での実データは L2 のテストで副次的に取れる |
| L6: security を後回しにしても後で締めたときに壊れない | requirement.md で security を後回しにすると決めている |

## 使った手法と選定理由

| 手法 | 使ったか | 理由 |
|---|---|---|
| 戦略テスト | 使う | dozou に失敗データが無く、agent がどこで止まるかも分からない。問題が曖昧な段階なので、実際に通して摩擦の在り処を見る |
| システムモデリング | 使わない | 突き合わせる実データが無く、効果を数値で見積もる段階ではない |
| Wardley マップ | 使わない | 5 年先まで効かせる戦略ではない。model の進化が速いという論点 (診断の視点 ④) は未解決のまま残す |

## 戦略テストの記録

- **テストした切り口 (最も狭く、最も深い部分)**: 次の 2 つを、この順に試す。
  1. (ii) data に依存しない小さな機能 (補助 script など)。原因を harness に絞り込みやすい簡単な切り口。
  2. (i) MoneyForward の CSV 1 ファイルを dlt で取り込む機能。personal-data-platform の戦略テストの最初の一歩を兼ねる、複雑な切り口。dozou 固有の完了判定 (L1) も試せる。

  各機能の結果を見て harness を改善し、次の機能で再び試すループを回す。ほかの data source や機能も対象に含めてよい。
- **最初の構成**: superpowers、pre-commit、PR template に、walkinglabs の最小構成の 4 file (`AGENTS.md`、`init.sh`、`claude-progress.md`、`feature_list.json`) を足したもの。探究の B 案 (最小限で始め、失敗が起きた箇所から育てる) の検証を兼ねる。補足調査で保留していた JSON の feature list は、walkinglabs の最小構成に含まれるため、テスト開始時から入れることにした (2026-11-27)。agent が変えてよい項目を絞る運用は、テスト中に必要になってから検討する。設計は [2026-11-27-agent-harness-minimal-design.md](../../superpowers/specs/2026-11-27-agent-harness-minimal-design.md) を参照。
- **spec の扱い**: 当面は人間が spec の承認だけを行う。最終目標は spec の作成も含めて agent に任せること。
- **スポンサー**: 本人
- **ガイド**: 本人
- **週次会議**: 日曜日に 15 分の振り返り (本人のみ)。介入の記録、やり直しの有無、増えた運用作業を見る。
- **期間**: 2026-11-30 頃に開始。2027-01-04 に中間見直し。上限は 2027-03-31。
- **指標**:
  - L2: spec を承認してから PR ができるまでに人間が介入した回数と種類 (permission の確認 / 判断の依頼 / 品質不足のやり直し)。設計上人間だけが行う確認 (by-design) は記録するが、数には含めない (2026-12-06)
  - L1: PR を review した時点で完了基準を満たしていたか (やり直しの回数)。完了基準を満たしていても、PR の後に review の指摘の修正を頼んだものはやり直しに数える (2026-12-06)
  - L5: harness を新しい環境で再現するのに必要な手作業の数、テストを通して増えた人手の定期運用作業の数
- **先に決めた終了条件**:
  - 2 機能続けて介入 0 回かつやり直し 0 回なら、方針策定 (step-4-policy) に進む。
  - 3 機能続けて同じ種類の介入が起きるなら、その種類を診断に戻して切り口を変える。

### 学びのログ

| 日付 | 観察したこと | 立てた仮説 | 打った手 | 次の一手 |
|---|---|---|---|---|
| 2026-11-30 (11-29 分) | 1 機能目の `agent-data-tooling` では、spec の承認から PR までに 5 回介入し、すべて permission だった (plugin の導入、`/mcp` の接続の目視確認、`settings.json` の編集、`brew install`)。やり直しは 0 回である (PR 後の `.tool-versions` の追加は範囲の追加とした)。progress の Interventions は 8 行だったが、transcript には人間の発言が 16 件あった。PR 後の介入と commit e67571d は記録されていなかった。起動手順も人間の指示で始まった | permission は、repo の外にある tool (plugin、CLI、MCP) を入れる場面に集中する。progress の entry は PR の前に書くため、PR 後の介入を構造的に取りこぼす | 介入の集計に、progress に加えて transcript を手作業で併用することにした | 2 機能目 (`mf-csv-ingest`) でも permission が起きるかを見る。PR 後の介入の記録方法を考える |
| 2026-12-06 | 2〜12 機能目の 11 feature が pass した (うち 6 件は harness や tooling の feature)。spec の承認から PR までの decision は、10 件で superpowers の実行方法の質問 (Native か Subagent-driven か) だった。これを除くと ponytail-audit は介入 0 回だった。permission は、外部の tool の導入から、実データや新しい session での確認 (設計上人間だけが行うもの、6 件) に移った。PR の後に review の Minor の修正を頼んだものが 4 件あり、完了基準を満たしていなかった不具合は mf-csv-ingest の 2 件だった。終了条件「3 機能続けて同じ種類の介入」は、decision について文字どおりには満たした | decision の連続は戦略の当ての問題ではなく、flow の確認の摩擦である。人間が求める品質は、spec の完了基準より高いところにある | 実行方法は agent の推奨で進め、人間に確認しないと AGENTS.md に定めた。終了条件を理由に診断には戻らない。by-design を介入の種類に足し、終了条件の数から外した。PR の後の Minor の修正依頼は rework に数える | 実行方法の質問が消えて、介入 0 回の feature が続くかを見る。PR の後の Minor の修正依頼を減らす手 (review の基準を spec に入れるなど) を考える |
| 2026-12-13 | 13〜16 機能目の 4 feature が pass した (うち 2 件は harness の feature)。実行方法の質問は消えたが、plan の承認待ちが 4 件とも残った。これを除くと finance-gold は介入 0 回だった。ほかの介入は、secret-scan の permission 1 回 (古い hook の削除)、claude-security の permission 3 回 (設定の適用と再起動) と decision 2 回 (test の修正、git の例外)、todoist-ingest の decision 1 回 (`id` の型) である。PR の後の修正依頼は 0 件だった (todoist-ingest の 2 列の追加は範囲の追加とした)。終了条件「3 機能続けて同じ種類の介入」は、decision について再び文字どおりには満たした | plan の承認待ちは、superpowers の `writing-plans` が、実行方法が決まっていても plan の review を待つよう指示しているために残った。PR の後の修正依頼が減ったのは、agent が Minor の多くを PR の前に直したためとみられる | spec の承認の後は plan の承認を待たずに実装に進むと AGENTS.md に定めた。decision の連続は flow の確認の摩擦なので、診断には戻らない | plan の承認待ちが消えて、介入 0 回の feature が続くかを見る。plan の誤りが PR の review まで残り、やり直しが増えないかも見る |

### 摩擦の在り処

テストを進めながら記録する。

- L2: permission の介入は、repo の外にある tool (Claude Code の plugin、brew で入れる CLI、MCP の接続確認) を導入する場面で起きた (2026-11-30)。
- L5: DuckDB CLI (brew)、duckdb-skills (claude.ai から導入)、`/mcp` の目視確認の 3 つが、repo だけでは再現できない手作業として増えた。asdf による version の固定は、逆に環境依存を減らした (2026-11-30)。
- 測定: progress の Interventions は PR の前に書かれるため、PR 後の介入が漏れる。transcript との突き合わせで差が見つかった (2026-11-30)。
- L2: superpowers の plan の後の実行方法の質問が、ほぼすべての feature で decision の介入になっていた (2026-12-06)。
- L2: permission は、実データでの実行と新しい session での確認に移った。どちらも agent に任せない設計である (2026-12-06)。
- L1: 完了基準は満たしていても、PR の後に人間が review の Minor の修正を頼む。人間の品質の期待が完了基準に入っていない (2026-12-06)。
- L5: plugin は `.claude/settings.json` から入るようになり、repo だけで再現できるようになった。DuckDB CLI は今も brew で入れ、version を人間が手で変えている。nodejs の脆弱性への対応が、人手の運用作業として出てきた (2026-12-06)。
- 測定: progress の記録の漏れは減ったが、merge の連絡と、その後の片付けの指示 (archive、branch と worktree の削除、main の pull) は、ほぼ毎回 transcript にだけある (2026-12-06)。
- 作り込み: 1 週間の 11 feature のうち 6 件が harness や tooling だった。診断の視点 ① (作り込みすぎ) のリスクとして、2027-01-04 の中間見直しで見る (2026-12-06)。
- L2: 実行方法の質問を止めても、plan の承認待ちが 4 件とも残った。superpowers の skill の手順による (2026-12-13)。
- L1: 実データで初めて見つかった不具合が 1 件あった。todoist-ingest の `activities.id` が 64 bit に収まらず、人間による初回の load が失敗した。PR の前に直したので、やり直しには数えない。agent は実データを読めないため、この種の不具合は人間の実行まで見つからない (2026-12-13)。
- L2: agent の見落としが 2 件あった。文書の変更で worktree を使わなかったこと (規則は修正済み) と、作業の開始時に remote を確かめず PR 40 を見落としたことである。起動手順には `git fetch` がない (2026-12-13)。
- L5: sandbox が `.git/worktrees` などへの書き込みを止めるため、worktree と branch の片付けの command を人間が約 10 回実行した。`brew install betterleaks` も手作業として増えた (2026-12-13)。
- L5: plugin は `.claude/settings.json` にあっても、dbt と security-guidance は人間が `claude plugin install` を実行する必要があった。2026-12-06 の「repo だけで再現できる」は、この 2 つには当てはまらない (2026-12-13)。
- 測定: finance-gold の実データでの確認が、`by-design` ではなく `permission` と記録されていた (2026-12-13)。
- 作り込み: 4 feature のうち 2 件が harness だった (2026-12-13)。

### 判断

未判断。終了条件のどちらかを満たした時点、または 2027-01-04 の中間見直しで判断する。

### テスト設計上のリスク

- スポンサーとガイドを同じ本人が兼ねるため、テスト結果を外から点検する人がいない。
- 機能と機能の間で harness を改善するときに、決まり (改善範囲や時間の上限) を設けない。診断の視点 ①「作り込みすぎて保守が運用予算を食う」への備えは無く、2027-01-04 の中間見直しで戦略テストの進み具合を見ることで確認する。

## 洗練の結果

### 診断に加える更新

- 条件 2 の期限: 「〜2027-01-04」を「上限 2027-03-31、延長可」と読み替える。条件の本体は期限ではなく「戦略テストを止めない」ことにある。
- 観察の追加: superpowers の brainstorming は人間との対話を前提にしている。「spec の作成から介入なし」という当てとぶつかる可能性がある。
- 観察の追加: spec は、人間の意図と完了基準が agent に渡る唯一の場所である。spec の作成から人間が抜けると、診断の中心課題 (完了基準が伝わらない) が悪化する可能性がある。

### 方針に持ち込む制約・前提

- superpowers は使いたいが、自律的な実行の妨げになる場合は外すことがある。
- 業務の harness 構成より、walkinglabs などの教科書的な手法をベースにする。
- spec の作成は、当面は人間が承認する形で始め、最終的には agent に任せる形へ移る。

### 捨てたアイデア

- 現時点では無い。

### 分からないままのこと

- テストの結果すべて (L1、L2、L5)。
- model と Claude Code の進化 (診断の視点 ④) をどう扱うか。
- 週次の振り返りで使う介入の記録を、どこからどう取るか。当面は、agent が `claude-progress.md` の Interventions に書いたものと、session の transcript の人間の発言を、手作業で突き合わせる (2026-11-30 に決定)。PR 後の介入をどこに記録するか、突き合わせをどう自動化するかは未解決である。
- 外部の skill や plugin を取り込むときの審査 (version の pin、scan、権限の制限) をどこまで決めるか。security の後回しと関わる。

### 保留した解決策案

ステップ 4 (方針) で検討する。

- 週次の振り返りの定期化。候補と制約は次のとおり。
  - cloud の scheduled task (`/schedule`): 自動で動くが、Mac にある session の記録は読めない。cloud での無人実行は現時点で考えていない。
  - Mac の launchd などから `claude -p` を起動する: session の記録を読めるが、Mac が常時起動ではないため実行されないことがある。
  - 振り返り用の skill / slash command を作り、日曜に手動で実行する: 自動ではないが、環境に依存しない。
- 介入の記録を、session の transcript (`~/.claude/projects`) から集計する。

補足調査 ([research-skills-plugins.md](research-skills-plugins.md)) から加えた候補は次のとおり。
テスト開始前には入れず、テスト中に実際に起きた介入ややり直しへの対策として検討する。
先に入れると、L2 の観測に最小構成の挙動と plugin の効果が混ざり、B 案の検証にならないためである。

- superpowers の brainstorming が「介入なし」とぶつかった場合の代わりとして、feature-dev (Anthropic 公式) を使う。
- L1 (完了判定) への打ち手として、作る agent と評価する agent を分ける (Anthropic の evaluator)。
- 切り口 (i) (MoneyForward の取り込み) の補助として、dlt の AI harness や dbt Labs の dbt-agent-skills を使う。

## 次の洗練の予定

- 2026-11-30 頃に戦略テストを始め、毎週日曜の振り返りで学びのログに追記する。
- 2027-01-04 に中間見直しを行う。
- 終了条件を満たしたら step-4-policy に進む。診断が間違っていたと分かったら step-2-diagnosis に戻る。

## 参照

- [探究](./01-exploration.md)
- [診断](./02-diagnosis.md)
- [要件](./requirement.md)
- [補足調査: 自律実行に有用な skill / plugin](./research-skills-plugins.md)
- [personal-data-platform の洗練](../personal-data-platform/03-refinement.md)
