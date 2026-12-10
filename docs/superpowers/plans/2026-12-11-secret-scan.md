# secret scan と実データの CSV の check の Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** pre-commit で、betterleaks による secret の scan と、`tests/fixtures/` の外の `.csv` の拒否を行う。

**Architecture:** `.pre-commit-config.yaml` の `local` に hook を 2 つ足す。CSV の check は pre-commit 組み込みの `language: fail` で、code を書かない。betterleaks は brew の binary を `language: system` で呼ぶ。

**Tech Stack:** pre-commit (uv.lock で固定)、betterleaks 1.10.1 (brew)、pytest

**Spec:** `docs/superpowers/specs/2026-12-11-secret-scan-design.md`

## Global Constraints

- betterleaks に `--validation` を付けない。`--redact` を付ける。
- betterleaks の hook の entry は、公式の `betterleaks-system` と同じにする: `bash -o pipefail -c 'git diff --cached --no-ext-diff --no-textconv --no-color --src-prefix=a/ --dst-prefix=b/ | betterleaks stdin --git-diff --redact "$@"' --`
- CSV の hook: `files: (?i)\.csv$`、`exclude: ^tests/fixtures/`。
- pytest は `.claude/rules/pytest.md` に従う (class、Given/When/Then、`criterion` marker、`tmp_path` の下だけに書く)。
- `.git/hooks` は sandbox から書けない。`rm .git/hooks/pre-commit.legacy` は人間が行う。

## Review Focus

- 日本語と空白を含む名前 (`収入・支出詳細_2026-01-01_2026-01-31 (1).csv`) の CSV も拒否される。Task 1 の parametrize に入れる。
- `tests/fixtures/` の下の深い階層 (`tests/fixtures/money_forward/a.csv`) は通る。Task 1 に入れる。
- `fixtures` という名前が別の場所にあっても通らない (`tests/ingestion/fixtures/a.csv`)。Task 1 に入れる。
- `.csv` 以外の file (`README.md`) では hook が失敗しない。Task 1 に入れる。
- 外の CSV を `git rm` で消す commit は止めない。pre-commit は削除した file を hook に渡さないので、test は足さず、Task 3 の review で確かめる。

---

### Task 1: `reject-data-csv` の hook

**Files:**

- Create: `tests/test_pre_commit_config.py`
- Modify: `.pre-commit-config.yaml`

**Interfaces:**

- Produces: hook id `reject-data-csv`

- [ ] **Step 1: test を書く**

`tests/test_pre_commit_config.py`。module docstring は「pre-commit の設定 (.pre-commit-config.yaml) の hook の振る舞いを test する。」。

file の先頭の helper `run_hook(repo: Path, hook_id: str, path: str) -> subprocess.CompletedProcess`:
`repo` で `git init -q` し、repo の root の `.pre-commit-config.yaml` を `repo` に写し、`repo / path` に 1 行の file を作り、`[sys.executable, "-m", "pre_commit", "run", hook_id, "--files", path]` を `cwd=repo`、`capture_output=True, text=True` で実行して返す。

```python
class TestRejectDataCsv:
    @pytest.mark.criterion("secret-scan", "1")
    @pytest.mark.parametrize(
        "path",
        [
            "data.csv",  # repo の root
            "ingestion/data.csv",  # 下の階層
            "export.CSV",  # 拡張子が大文字
            "収入・支出詳細_2026-01-01_2026-01-31 (1).csv",  # 日本語と空白、browser の名前の揺れ
            "tests/ingestion/fixtures/data.csv",  # tests/fixtures/ ではない fixtures
        ],
    )
    def test_rejects_a_csv_when_it_is_outside_the_fixtures(self, tmp_path, path):
        # When
        result = run_hook(tmp_path, "reject-data-csv", path)

        # Then
        assert result.returncode == 1
        assert "tests/fixtures/" in result.stdout

    @pytest.mark.criterion("secret-scan", "1")
    @pytest.mark.parametrize(
        "path",
        [
            "tests/fixtures/money_forward/data.csv",  # fixtures の下の CSV
            "README.md",  # CSV ではない
        ],
    )
    def test_passes_a_file_when_it_is_a_fixture_or_not_a_csv(self, tmp_path, path):
        # When
        result = run_hook(tmp_path, "reject-data-csv", path)

        # Then
        assert result.returncode == 0
```

- [ ] **Step 2: test が失敗することを確かめる**

Run: `uv run --frozen pytest tests/test_pre_commit_config.py -v`
Expected: rejects の 5 件が FAIL (hook id がないので pre-commit が exit 1 にするが、stdout に `tests/fixtures/` がない)。passes の 2 件も FAIL (exit 1)。

- [ ] **Step 3: hook を足す**

`.pre-commit-config.yaml` の `local` の `hooks` に `id: reject-data-csv`、`name: reject data CSV outside tests/fixtures/`、`language: fail`、`files: (?i)\.csv$`、`exclude: ^tests/fixtures/` を足す。`entry` は失敗の message で、「実データを commit しない。fixture の CSV は tests/fixtures/ に置く」旨を英語で書き、`tests/fixtures/` という文字列を含める。

- [ ] **Step 4: test が通ることを確かめる**

Run: `uv run --frozen pytest tests/test_pre_commit_config.py -v`
Expected: 7 passed

Run: `uv run --frozen pre-commit run reject-data-csv --all-files`
Expected: Passed (今の fixture は通る)

- [ ] **Step 5: commit**

```bash
git add tests/test_pre_commit_config.py .pre-commit-config.yaml
git commit -m "feat: reject data CSV outside tests/fixtures/"
```

### Task 2: betterleaks の hook と文書

**Files:**

- Modify: `.pre-commit-config.yaml`
- Modify: `README.md` (準備の手順、asdf の `asdf install` の後)
- Modify: `AGENTS.md` (プロジェクト構成の表の `.pre-commit-config.yaml` の行)

pytest は足さない (spec: brew の binary に依存するため)。

- [ ] **Step 1: 架空の secret が今は止まらないことを確かめる**

scratchpad に使い捨ての git repo を作り、repo の `.pre-commit-config.yaml` を写す。架空の token を実行時に作って file に書き、`git add` する (token を repo の file や plan に書かない)。

```bash
d=$(mktemp -d "$SCRATCH/leak.XXXXXX") && cd "$d" && git init -q && cp "$REPO/.pre-commit-config.yaml" .
printf 'token = "ghp_%s"\n' "$(python3 -c 'import secrets,string;print("".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(36)))')" > leak.txt
git add leak.txt && "$REPO/.venv/bin/python" -m pre_commit run betterleaks
```

Expected: hook id がないので exit 1 (`No hook with id betterleaks`)。

- [ ] **Step 2: hook を足し、comment を直す**

`local` の `hooks` の先頭に `id: betterleaks`、`name: betterleaks`、Global Constraints の entry、`language: system`、`pass_filenames: false` を足す。先頭の comment を「uv.lock で固定した tool を使う。betterleaks だけは brew で入れる (README)」旨の英語に直す。

- [ ] **Step 3: 架空の secret で失敗することを確かめる**

Step 1 の repo で `cp "$REPO/.pre-commit-config.yaml" .` し直して同じ command を実行する。
Expected: exit 1、`leaks found` が出て、出力に `ghp_` に続く値が出ない (`REDACTED`)。終わったら repo を消す。

- [ ] **Step 4: README と AGENTS.md**

README の準備の手順に `brew install betterleaks` の手順を足す。AGENTS.md の表の `.pre-commit-config.yaml` の行の check の列に、betterleaks (secret) と `tests/fixtures/` の外の CSV の拒否を足す。

Run: `uv run --frozen pre-commit run --all-files`
Expected: すべて Passed か Skipped。

- [ ] **Step 5: commit**

```bash
git add .pre-commit-config.yaml README.md AGENTS.md
git commit -m "feat: scan staged changes for secrets with betterleaks"
```

### Task 3: legacy hook の削除と完了の確認

- [ ] **Step 1: 人間に `rm .git/hooks/pre-commit.legacy` を依頼する**

Interventions に `permission` で記録する。

- [ ] **Step 2: 完了基準 2 を実際の repo で確かめる**

repo の root に Task 2 Step 1 と同じ方法で `leak.txt` を作って `git add` し、`git commit -m "test: leak"` を実行する。
Expected: commit が失敗し、gitleaks の出力 (`commits scanned`) がなく、betterleaks の hook が Failed、値は redact されている。その後 `git reset -q leak.txt && rm leak.txt`。

- [ ] **Step 3: 完了基準 3 と 5**

Run: `betterleaks git . --redact` → `no leaks found`
Run: `bash init.sh` → exit 0

- [ ] **Step 4: review**

branch 全体の review と `/ponytail-review` を行い、AGENTS.md の規則で扱う。`git rm` で外の CSV を消す commit が止まらないことも確かめる。

- [ ] **Step 5: 記録**

`feature_list.json` の `secret-scan` に evidence と testedAt を書いて `pass` にし、`claude-progress.md` に entry を足して commit する。
