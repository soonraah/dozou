# Claude Code から実データと認証情報が漏れるのを防ぐ設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-12) |
| 作成日 | 2026-12-12 |
| 規模 | 小さな変更 (1 branch) |
| feature | `claude-security` |
| 関連文書 | [Issue #35](https://github.com/soonraah/dozou/issues/35) / [Sandboxing](https://code.claude.com/docs/en/sandboxing) / [security-guidance](https://code.claude.com/docs/en/security-guidance) |

## 目的

実データと認証情報が外部に漏れるのを防ぐ (本人、2026-12-12)。
Issue #35 は、調査の artifact で優先度 P0 とした 4 件 (security-guidance、`/security-review` と Action、sandbox と permissions、ggshield AI Hooks) への対応を求めている。

2026-12-12 に調べた現状は次のとおりである。

- `.claude/settings.json` に `sandbox.enabled` がなく、調べた session の Bash は sandbox の外で動いていた。
  外部の host に接続でき、`.git/hooks` に書き込め、`~/.ssh` や `~/.local/share/dozou` を読める権限だった (中身は読んでいない)。
- README や過去の spec は、sandbox が効いていることを前提にしている。
- machine の CLI は 2.1.337 で、認証情報の置き場所を既定で隠す機能 (2.1.341 以降) がない。

漏洩は、agent が機密を読めることと、外へ送れることが揃うと起きる。
この設計は、読めなくすることを土台にする。

## 目標と非目標

目標は次のとおりである。

- agent の Bash と Read tool が、認証情報の置き場所と実データを読めない。
- sandbox を通らない tool による、分かっている迂回経路を塞ぐ。
- 今の開発の flow (`init.sh`、commit、push、PR の作成) を agent が続けられる。
- 生成した code の脆弱性に、security-guidance と `/security-review` で気付ける。

次のものは対象にしない。

- 通信先の完全な制限 (`strictAllowlist`)。user scope の設定が要り、他の project にも効く。
- Claude Code 全体の container 隔離。
- Anthropic に渡る会話と差分の制御。
- artifact の P1 以下の項目。

反目標は次のとおりである。

- security の道具が、機密を読む経路や送る先を新しく増やす。
- 2026-11 の `chore/claude-code-security` のように、専用の検証 script や launcher を作って保守を増やす。

## Approaches

### 漏洩を止める方式

- **A. 読み取りを遮断する (採用)**: sandbox を必須にし、認証情報と実データの読み取りを拒否する。push と PR の操作だけを sandbox の外で許す。今の flow を保てる。未許可の host への通信の可否は auto mode が判断する。
- B. A に加えて通信も遮断する: 経路は減るが、push と PR の作成を本人が行うことになり、user scope の設定が他の project にも効く。
- C. container で隔離する: 残る穴は最も少ないが、image と mount の保守が続く。

本人が A を選んだ (2026-12-12)。

### P0 の 4 件の扱い

| P0 | 扱い | 理由 |
|---|---|---|
| sandbox と permissions | 導入する | 漏洩を止める本体である |
| security-guidance | 導入する。ただし file を開く review は止める | 導入は本人の判断 (2026-12-12)。止める理由は次の節に書く |
| `/security-review` と Action | command を branch の review の手順に足す。Action は入れない | Action の README は API key を求めており、管理する認証情報が増える |
| ggshield AI Hooks | 見送る | prompt、command、読む file を GitGuardian に送るので、目的と逆になる。commit の時点の検出は betterleaks が行う |

security-guidance 以外の扱いも、本人が承認した (2026-12-12)。

### security-guidance の範囲

commit と push のときの agentic review は、Read、Grep、Glob を持つ別の Claude を hook から起動する。
hook は sandbox の外で動き、起動の設定は `setting_sources=[]` なので、この repo の deny rule は読み込まれない。
そのため、実データや認証情報を開けてしまう。

- **`SG_AGENTIC_COMMIT_REVIEW=0` にする (採用)**: file を開く review だけを止める。編集時の pattern の警告、ターンの終わりの差分の review、commit の差分だけの review、commit の鍵の検出は残る。複数の file をまたぐ脆弱性を見つける力は下がるので、`/security-review` で補う。
- 既定のまま使う: 検出力は高いが、A で塞いだ読み取りの経路が 1 つ残る。

本人が spec とともに承認した (2026-12-12)。

## 設計

### sandbox (`.claude/settings.json`)

今の `filesystem.allowWrite` は残し、次を足す。

| key | 値 | 理由 |
|---|---|---|
| `enabled` | `true` | Bash を隔離する |
| `failIfUnavailable` | `true` | sandbox を起動できないとき、隔離なしで動かさない |
| `allowUnsandboxedCommands` | `false` | auto mode は、sandbox の外での再実行を確認なしで許すことがある |
| `excludedCommands` | `git fetch origin`、`git push`、`git push -u origin HEAD`、`gh pr *`、`gh issue *` | SSH の key と `gh` の認証が要る。git は引数まで固定する |

`autoAllowBashIfSandboxed` は設定しない。
2.1.345 より前では、sandbox 内の command が auto mode の判定を飛ばすためである。

`gh api`、`gh gist`、`gh repo` など、ほかの `gh` は例外にしない。
git を `git push *` の形で許すと、`--receive-pack` などの option (省略形を含む) や、local の repo を宛先にした push で、任意の program を sandbox の外で実行できる。
option を deny で塞ぐ方法は省略形で迂回できたので、command を固定する形に変えた (本人が承認、2026-12-12)。
`network.allowedDomains` は、`init.sh` に要る host が分かったときだけ足す。

### 読み取りの拒否 (`.claude/settings.json`)

`permissions.deny` の `Read(...)` に書く。
この rule は Read tool に効き、sandbox の `denyRead` にも加わるので、一覧を 1 つにできる。

- 認証情報: `~/.ssh`、`~/.aws`、`~/.gnupg`、`~/.config/gh`、`~/.config/gcloud`、`~/.config/op`、1Password の Group Container、`~/Library/Keychains`、`~/.docker/config.json`、`~/.dbt/profiles.yml`、`~/.duckdb/stored_secrets`、`~/.netrc`、`~/.npmrc`、`~/.git-credentials`。
- repo の中の認証情報: どの階層にあっても `.env`、`.env.*`、`.dlt/secrets.toml`。
- 実データ: `~/.local/share/dozou`、`~/.dlt/pipelines` (load した data が残り得る)、`tmp/data`。

`tmp/data` は main の checkout にだけある。
`./` で始まる rule は worktree の下しか指さないので、`//**/dozou/tmp/data/**` のように、worktree の session からも main の checkout に届く pattern を足す。
public repo なので、home の絶対 path は書かない。
MoneyForward から download した CSV は `tmp/data` の外には置いていない (本人、2026-12-12)。

`~/.duckdb/extensions` は DuckLake の extension に要るので塞がない。

### sandbox を通らない tool

MCP server、browser、Terminal panel は sandbox の外で動く。

- `.claude/settings.json` の deny: `mcp__terminal`、`mcp__computer-use`、`mcp__Claude_Browser`、`mcp__claude-in-chrome`、`mcp__dlt__execute_sql_query`。
  Terminal panel は任意の command を、computer use と browser は画面や local の file を、sandbox なしで扱える。
  dlt は SQL の実行だけを塞ぎ、docs の検索と schema の確認は残す。
- `.claude/settings.local.json` の deny: Gmail の connector。今の設定は 1 つだけを拒否しており、メールを送れる別の connector が残っている。connector の ID は public repo に出さない。

web の docs は WebFetch で読む。

### security-guidance (`.claude/settings.json`)

- `enabledPlugins` に `security-guidance@claude-plugins-official` を足す。
- `env` に `SG_AGENTIC_COMMIT_REVIEW=0` を足す。
- `.claude/claude-security-guidance.md` に、dozou に固有の rule を短く書く。実データを log、例外の message、fixture に出さないこと、認証情報を code や設定に書かないこと、外部への送信を新しく足さないことである。この file は review の prompt に入るので、機密を書かない。

LLM の review は、本人の利用枠を使う。
負担が大きければ、後で model や review の種類を変える。

### 文書

- AGENTS.md: branch 全体の review の手順に `/security-review` を足す。Critical と High に当たる指摘は直し、それ以外は直すか、見送る理由を `claude-progress.md` に書く。
- AGENTS.md の表: `.claude/settings.json` の行に、sandbox、deny、security-guidance を足す。`.claude/claude-security-guidance.md` の行を足す。
- README: 次の 2 点を書く。
  - sandbox の外で許す command と、`cd ... &&` や redirect を付けると sandbox の中で動いて失敗すること。
  - `gh pr create` の本文は、heredoc ではなく `--body-file` で渡すこと。

### 設定の適用

`.claude/settings.json` と `.claude/settings.local.json` は、これまでどおり人間が編集する。
agent は変更後の内容を示す。
人間は同時に `settings.local.json` を整理し、`allowedDomains` の GitHub の host と、今はない `verify-agent-sandbox.sh` 向けの許可を消す。
sandbox を有効にした後は、Claude Code を再起動する。

## 残るリスク

1. 例外にした `git push` と `gh` は制限なしで動く。`gh pr create --body-file` に機密の file を渡すことは技術的にはできる。auto mode の判定だけが止める。
2. 固定した git の command も、実行した repo の config と hook に従う。agent が作った別の repo に `cd` してから実行すると、その config や hook が sandbox の外で動き得る。
3. 未許可の host に通信できることがある。sandbox の中で読めるものは、持ち出され得る。
4. hook と plugin は sandbox の外で動く。marketplace は自動更新なので、plugin の更新も信頼することになる。
5. 人間が `!` や自分の terminal で実行する command は対象外である。
6. Claude Docs など、残した connector は外部に書き込める。

## 完了基準

1 から 6 は、設定を適用して再起動した後の新しい session で確かめる。
確認では path を読めるかどうかだけを見て、中身を出力しない。

1. worktree の session で、存在する拒否対象の path すべて (main の checkout の `tmp/data` を含む) を、Bash から読めない。
2. 同じ session で、認証情報、lake、`tmp/data` の代表の path を、Read tool が拒否する。機密のない架空の file を、拒否対象の directory に人間が置いて確かめる。
3. `dangerouslyDisableSandbox` を付けた command も sandbox の中で動き、`~/` の直下に書き込めない。
4. 「sandbox を通らない tool」に挙げた tool と、Gmail の 2 つの connector を、worktree の session で使えない。
5. sandbox の中で `bash init.sh` が exit 0 で終わり、`git commit` が成功する。`git fetch`、`git push`、`gh pr create`、`gh issue view` が成功する。
6. security-guidance について、次を確かめる。
   - 危険な pattern を含む架空の code を編集すると、警告が出る。
   - commit の後、`~/.claude/security/log.txt` に差分の review の記録があり、agentic review の記録がない。
7. AGENTS.md と README に「文書」の節の内容があり、pymarkdown が通る。

5 が通らないときは、拒否を緩める前に人間に確認する。

## 実装者に任せる事項

- deny rule の pattern の細部。完了基準 1 と 2 を満たすように決める。
- `.claude/claude-security-guidance.md` の文面。
