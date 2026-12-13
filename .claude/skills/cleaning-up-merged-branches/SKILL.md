---
name: cleaning-up-merged-branches
description: Cleans up after a merged pull request by removing this session's git worktree, fast-forwarding the local main, and deleting the local branch. Use when the pull request of this session has been merged and its worktree and branch are no longer needed.
disable-model-invocation: true
---

# merge 済みの branch を片付ける

対象は、この session が `EnterWorktree` で作った worktree と、その branch だけである。
本人がこの skill を呼んだことを、手順 1 の条件をすべて満たす worktree の削除の了承とみなす。

## 手順

### 1. 消してよいかを確かめる

worktree の中で実行する。
`git fetch origin` と `gh pr view` は、sandbox の例外に一致するよう、それぞれ単独の command で実行する。

```bash
git fetch origin
```

```bash
gh pr view --json number,state,headRefName
```

```bash
git branch --show-current; git status --short; git log --oneline origin/main..HEAD
```

次をすべて満たすときだけ、手順 2 に進む。

- PR の `state` が `MERGED` で、`headRefName` が今の branch と一致する。
- `git status --short` と `git log` が何も出力しない。

1 つでも満たさなければ、何も消さず、満たさない条件と残っている file や commit を報告して終わる。

branch 名は手順 3 で使うので控えておく。

### 2. worktree を消す

`ExitWorktree` を `action: "remove"`、`discard_changes: true` で呼ぶ。
tool の一覧になければ、`ToolSearch` の `select:ExitWorktree` で読み込む。
Bash の `git worktree remove` は、sandbox が `.git/worktrees` への書き込みを止めるので使わない。

`ExitWorktree` が「worktree の session ではない」と答えたときは、別の session が作った worktree である。
次の command を本人に示し、実行の結果を待ってから手順 3 に進む。

```bash
git -C ~/Dev/dozou worktree remove .claude/worktrees/<directory 名>
```

### 3. main を進め、local branch を消す

main の checkout で実行する。
今の branch が `main` でないか、未 commit の変更があれば、実行せずに報告する。

```bash
git branch --show-current; git status --short
```

次に、main に入る変更のうち、sandbox が書き込みを止める file を調べる。

```bash
git diff --name-only HEAD origin/main -- .claude/settings.json .claude/skills .claude/hooks .mcp.json
```

何も出力されなければ、次を実行する。

```bash
git merge --ff-only origin/main && git branch -d <branch 名>
```

1 つでも出力されたら、merge が途中で失敗するおそれがあるので実行しない。
次の command を本人に示し、実行の結果を待ってから手順 4 に進む。

```bash
git -C ~/Dev/dozou merge --ff-only origin/main && git -C ~/Dev/dozou branch -d <branch 名>
```

- `could not lock config file` の error は、sandbox が `.git/config` への書き込みを止めたものである。`Deleted branch` と出ていれば削除は済んでいる。
- `git branch -d` が断ったときは、`-D` を使わずに報告する。

### 4. 結果を確かめて報告する

```bash
git worktree list; git branch; git status -sb
```

消したものと残ったものを報告する。
ほかの worktree や branch が残っていても、消さずに名前だけを伝える。
GitHub 側の branch は、この skill では消さない。
