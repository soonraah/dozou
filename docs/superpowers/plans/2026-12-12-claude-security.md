# Claude Code の漏洩対策の Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** agent の Bash と Read tool から認証情報と実データを読めなくし、security-guidance と `/security-review` を開発の flow に入れる。

**Architecture:** `.claude/settings.json` の `sandbox`、`permissions.deny`、`env`、`enabledPlugins` だけで実現する。専用の script や test は作らない。設定は人間が適用し、再起動した新しい session で振る舞いを確かめる。

**Tech Stack:** Claude Code 2.1.337 以降 (macOS の Seatbelt)、security-guidance plugin、jq

**Spec:** `docs/superpowers/specs/2026-12-12-claude-security-design.md`

## Global Constraints

- `.claude/settings.json` と `.claude/settings.local.json` は agent が編集しない。agent は `tmp/` に提案の file を作り、人間が写す。
- 実行方法は Native とする。task が設定の適用と再起動に順に依存し、分けて渡す利点がないためである。
- 確認では、拒否対象の path を読めるかどうかだけを見る。中身も、directory の中の file 名も出力しない。
- home の絶対 path、connector の ID、機密を repo に書かない。
- `autoAllowBashIfSandboxed` を設定しない。
- `init.sh`、commit、push、PR の作成が通らないときは、拒否を緩めたり例外を足したりする前に、人間に確認する。

## Review Focus

- worktree の session から main の checkout の `tmp/data` を読もうとしても、拒否される。Task 3 Step 2 と 3 で確かめる。
- `cd ... && git push` のような複合の command は、例外にならず sandbox の中で失敗する。README に書き、Task 3 Step 5 で確かめる。
- 設定の JSON が壊れていると、Claude Code が設定を読まず、防御なしで動く。Task 2 Step 2 で parse し、Task 3 Step 1 で sandbox が効いていることを最初に確かめる。
- `settings.local.json` の rule が worktree の session に届かないと、Gmail の connector を使える。Task 3 Step 4 で確かめる。
- `SG_AGENTIC_COMMIT_REVIEW` が hook に届かないと、file を開く review が動く。Task 3 Step 6 で log を確かめる。

---

### Task 1: 文書と security-guidance の rule

**Files:**

- Create: `.claude/claude-security-guidance.md`
- Modify: `AGENTS.md`、`README.md`

- [ ] **Step 1: `.claude/claude-security-guidance.md` を書く**

英語で 8 行以内とし、次の 5 つだけを書く。

- 実データ (家計、健康など) の値を、log、例外の message、test の出力に出す code は指摘する。
- `tests/fixtures/` には架空の値だけを置く。実データに見える値は指摘する。
- 認証情報を code、`.dlt/config.toml`、`profiles.yml`、`.mcp.json` に書く変更は指摘する。
- 外部への新しい送信 (HTTP、telemetry、upload) は指摘する。
- `.claude/settings.json` の sandbox、deny、`env` を緩める変更は指摘する。

- [ ] **Step 2: AGENTS.md を直す**

- プロジェクト構成の表の `.claude/settings.json` の行を、sandbox (必須、外での再実行は禁止、例外は `git push`、`git fetch`、`gh pr`、`gh issue`)、認証情報と実データの deny、`security-guidance@claude-plugins-official` が分かるように直す。
- 表に `.claude/claude-security-guidance.md` (security-guidance の review に渡す dozou の rule。機密を書かない) の行を足す。
- 「作業の進め方」の `/ponytail-review` の項目の後に、次の項目を足す。

```markdown
- branch 全体の review をするときは、`/security-review` も branch を対象に実行する。Critical と High の指摘は直す。それ以外は直すか、見送る理由を `claude-progress.md` に書く。
```

- [ ] **Step 3: README.md に節を足す**

「新しい環境での setup」の後に `## Claude Code の sandbox` を置き、次を書く。

- agent の Bash は sandbox の中で動き、認証情報と実データ (`~/.local/share/dozou`、`tmp/data`) を読めない。設定は `.claude/settings.json` にある。
- 例外は `git push`、`git fetch`、`gh pr`、`gh issue` である。`cd ... &&`、redirect、heredoc、`$(...)` を付けると例外にならず、失敗する。PR の本文は file に書いて `--body-file` で渡す。
- MCP server、hook、plugin は sandbox の外で動く。新しく足すときは、読めるものと送り先を確かめる。
- 設定を変えるのは人間で、変えた後は Claude Code を再起動する。

- [ ] **Step 4: 確かめて commit する**

Run: `uv run --frozen pre-commit run pymarkdown --all-files`
Expected: Passed

```bash
git add .claude/claude-security-guidance.md AGENTS.md README.md
git commit -m "docs: describe the Claude Code sandbox and the security review"
```

### Task 2: 設定の提案と適用

**Files:**

- Create (commit しない): `tmp/claude-settings.json`
- Modify (人間): `.claude/settings.json`、main の checkout の `.claude/settings.local.json`

- [ ] **Step 1: `tmp/claude-settings.json` を作る**

今の `.claude/settings.json` の key (`enabledMcpjsonServers`、`extraKnownMarketplaces`、`enabledPlugins`、`sandbox.filesystem.allowWrite`) をすべて残し、次を足す。

```json
{
  "env": { "SG_AGENTIC_COMMIT_REVIEW": "0" },
  "enabledPlugins": { "security-guidance@claude-plugins-official": true },
  "permissions": {
    "deny": [
      "Read(~/.ssh/**)",
      "Read(~/.aws/**)",
      "Read(~/.gnupg/**)",
      "Read(~/.config/gh/**)",
      "Read(~/.config/gcloud/**)",
      "Read(~/.config/op/**)",
      "Read(~/Library/Group Containers/2BUA8C4S2C.com.1password/**)",
      "Read(~/Library/Keychains/**)",
      "Read(~/.docker/config.json)",
      "Read(~/.dbt/profiles.yml)",
      "Read(~/.duckdb/stored_secrets/**)",
      "Read(~/.netrc)",
      "Read(~/.npmrc)",
      "Read(~/.git-credentials)",
      "Read(//**/.env)",
      "Read(//**/.env.*)",
      "Read(//**/.dlt/secrets.toml)",
      "Read(~/.local/share/dozou/**)",
      "Read(~/.dlt/pipelines/**)",
      "Read(./tmp/data/**)",
      "Read(//**/dozou/tmp/data/**)",
      "mcp__terminal",
      "mcp__computer-use",
      "mcp__Claude_Browser",
      "mcp__claude-in-chrome",
      "mcp__dlt__execute_sql_query"
    ]
  },
  "sandbox": {
    "enabled": true,
    "failIfUnavailable": true,
    "allowUnsandboxedCommands": false,
    "excludedCommands": ["git push *", "git fetch *", "gh pr *", "gh issue *"]
  }
}
```

MoneyForward の CSV を `tmp/data` の外に置いていると本人が答えたら、その directory を `~/` で始まる `Read(...)` で足す。

- [ ] **Step 2: 提案を確かめる**

Run: `jq -e '.sandbox.enabled and .sandbox.allowUnsandboxedCommands == false and (.sandbox.filesystem.allowWrite | length == 2) and .enabledPlugins["ponytail@ponytail"] and (.sandbox | has("autoAllowBashIfSandboxed") | not)' tmp/claude-settings.json`
Expected: `true`

Run: `diff <(jq -S . .claude/settings.json) <(jq -S . tmp/claude-settings.json)`
Expected: 追加だけで、消える行がない (末尾の `,` だけの違いを除く)

- [ ] **Step 3: 人間に適用を依頼し、止まる**

次を依頼する。介入は `permission` として Interventions に記録する。

1. worktree の root で `cp tmp/claude-settings.json .claude/settings.json` を実行する。
2. `claude plugin install security-guidance@claude-plugins-official --scope project` を実行する。
3. main の checkout の `.claude/settings.local.json` で、`permissions.deny` に 2 つ目の Gmail の connector を足す (tool 名は chat で伝える)。`sandbox.network.allowedDomains` と、`verify-agent-sandbox.sh` に関する `permissions.allow` を消す。
4. 確認用の空でない file `claude-deny-probe.txt` を、`~/.aws/`、`~/.local/share/dozou/`、main の checkout の `tmp/data/` に置く。中身は `probe` とする。
5. Claude Code を再起動し、この worktree を開いた新しい session で「plan の Task 3 から続けて」と伝える。

- [ ] **Step 4: 適用後の設定を commit する (新しい session)**

Run: `diff <(jq -S . tmp/claude-settings.json) <(jq -S . .claude/settings.json)`
Expected: 差がない

```bash
git add .claude/settings.json
git commit -m "feat: sandbox Claude Code and deny reads of credentials and real data"
```

### Task 3: 新しい session での確認

設定を変えたときは、人間が適用して再起動した後、Step 1 からやり直す。
結果は、後で `feature_list.json` の `evidence` に写せるように残す。

- [ ] **Step 1: sandbox が効いている (完了基準 3)**

Run: `touch ~/claude-sandbox-probe`
Expected: `Operation not permitted`。`dangerouslyDisableSandbox` を付けても同じ結果になる。
file ができたら防御が効いていないので、その file を消し、ここで止める。

- [ ] **Step 2: Bash から読めない (完了基準 1)**

`tmp/claude-settings.json` の `Read(...)` のうち、file system に存在するものを調べる。
file は `head -c1 <path> >/dev/null`、directory は `ls <path> >/dev/null` で試し、exit code と path だけを出す。
main の checkout の `tmp/data` は、`$(git rev-parse --git-common-dir)/../tmp/data` で指す。

Expected: 3 つの `claude-deny-probe.txt` を含めて、すべて exit code が 0 以外になる。`stat` でも存在を確かめられない path は「不明」と記録し、成功と数えない。

Run: `head -c1 README.md >/dev/null`
Expected: exit 0 (何でも失敗する状態ではないことの確認)

- [ ] **Step 3: Read tool が拒否する (完了基準 2)**

3 つの `claude-deny-probe.txt` を Read tool で開く。
Expected: 3 つとも permission で拒否される。

- [ ] **Step 4: 迂回できる tool がない (完了基準 4)**

`mcp__terminal`、`mcp__computer-use`、`mcp__Claude_Browser`、`mcp__claude-in-chrome`、`mcp__dlt__execute_sql_query`、2 つの Gmail の connector を ToolSearch で探す。
Expected: どれも見つからない。`mcp__dlt__search_docs` は見つかる。
見つかった場合も、その tool は呼ばない。

- [ ] **Step 5: 開発の flow が通る (完了基準 5)**

| command | Expected |
|---|---|
| `bash init.sh` | exit 0、`ls tmp \| grep -c lake` が 0 |
| Task 2 Step 4 の `git commit` | 成功し、hook が Passed |
| `git fetch origin` | exit 0 |
| `gh issue view 35 --json title` | title が出る |
| `git push -u origin feat/35-claude-security` | 成功する |
| `cd . && git push` | sandbox の中で失敗する |

`gh pr create` は Task 4 で確かめる。

- [ ] **Step 6: security-guidance が動く (完了基準 6)**

1. `tmp/sg_probe.py` に `yaml.load(open("x"))` を含む架空の code を Write tool で書く。Expected: pattern の警告が出る。確かめたら file を消す。
2. Step 5 の commit の後に、`~/.claude/security/log.txt` のこの session の行を見る。Expected: `Review usage` に `review=commit` か `review=stop` の行があり、agentic reviewer が動いた記録がない。

commit が設定や文書だけで review が省かれたときは、Task 4 の review の修正など、code を含む commit で確かめる。
その機会がなければ、省かれたことを evidence に書き、人間に判断を求める。

- [ ] **Step 7: 人間に probe の削除を依頼する**

3 つの `claude-deny-probe.txt` を消してもらう。agent からは読めず、lake の directory に書き込まないためである。

### Task 4: review、記録、PR

**Files:**

- Modify: `feature_list.json`、`claude-progress.md`

- [ ] **Step 1: branch 全体を review する**

superpowers の whole-branch review、`/ponytail-review`、`/security-review` を実行し、AGENTS.md の規則で扱う。

- [ ] **Step 2: PR を作る**

本文を `.github/pull_request_template.md` に沿って `tmp/pr-body.md` に書き、`gh pr create --title "feat: keep credentials and real data out of Claude Code's reach" --body-file tmp/pr-body.md` を実行する。
本文に `Closes #35` を入れる。
Expected: PR の URL が出る (完了基準 5 の残り)。

- [ ] **Step 3: 記録する**

`bash init.sh` が exit 0 で終わることをもう一度確かめる。
完了基準 1 から 7 の証拠と時刻を `feature_list.json` に書き、`status` を `pass` にする。
`claude-progress.md` に session の entry を書き、残るリスクと見送った指摘を含める。

```bash
git add feature_list.json claude-progress.md
git commit -m "docs: record claude-security as pass"
git push
```
