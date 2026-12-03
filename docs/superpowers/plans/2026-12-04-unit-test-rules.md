# unit test の rules Implementation Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** unit test の rules を `.claude/rules/unit-tests.md` に置き、既存の test 31 件をその rules に合わせる。

**Architecture:** test を `tests/ingestion/` に移し、class でまとめ、名前を変え、`criterion` marker と Given/When/Then の comment を足す。重複した定数と helper は `tests/ingestion/money_forward_helpers.py` に、`lake_env` は `tests/ingestion/conftest.py` に移す。test の本体は変えない。

**Tech Stack:** pytest、Python の `ast`、Markdown、TOML

**Spec:** [docs/superpowers/specs/2026-12-04-unit-test-rules-design.md](../specs/2026-12-04-unit-test-rules-design.md)

## Global Constraints

- test の本体 (code と assert) を変えない。足すのは comment の行と decorator だけである。
- helper の名前と引数を変えない。
- `.claude/settings.json` は編集しない。`.claude/rules/` への書き込みが拒否されたら止めて人間に頼む。
- 実データ (`tmp/data/`、`~/.local/share/dozou/`) と `.dlt/secrets.toml` は読まない。
- commit message は Conventional Commits にし、末尾に `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` を付ける。

## Review Focus

- `tests/ingestion/` が本物の `ingestion` package を隠さないこと。`__init__.py` を置かず、移した直後に pytest を通す。(Task 1)
- 本体の不変は `ast.dump` の比較で確かめる。diff は字下げで全行が変わるので証拠にならない。(Task 4)

---

### Task 1: file の移動と共通化

**Files:**

- Move: `tests/test_money_forward_parse.py`、`tests/test_money_forward_pipeline.py` → `tests/ingestion/`
- Create: `tests/ingestion/conftest.py`、`tests/ingestion/money_forward_helpers.py`
- Modify: `tests/conftest.py`

- [ ] `git mv` で 2 つの test file を `tests/ingestion/` に移す。
- [ ] `LakeEnv` と `lake_env` を `tests/ingestion/conftest.py` に移し、`tests/conftest.py` には `no_dlt_telemetry` だけを残す。
- [ ] 重複した定数 (`FIXTURES`、`JAN`) と helper を `money_forward_helpers.py` に移し、test file と conftest から import する。
- [ ] `uv run --frozen pytest -q` が 31 passed になることを確かめる。

### Task 2: class、rename、marker、Given/When/Then

**Files:**

- Modify: `tests/ingestion/test_money_forward_parse.py`、`tests/ingestion/test_money_forward_pipeline.py`、`pyproject.toml`

- [ ] `pyproject.toml` に `--strict-markers` と `criterion` marker を登録する。
- [ ] pipeline の test を `TestRun`、`TestTableCounts`、`TestNoDltTelemetry` に入れ、spec の表の順に並べる。
- [ ] spec の rename 表のとおりに名前を変え、marker を付ける。
- [ ] すべての test に Given/When/Then の comment を足す。
- [ ] module docstring を rules に合わせる。

### Task 3: rules と AGENTS.md

**Files:**

- Create: `.claude/rules/unit-tests.md`
- Modify: `AGENTS.md`

- [ ] spec の「rules」を `.claude/rules/unit-tests.md` に書く。
- [ ] AGENTS.md の構成表に `.claude/rules/` を足し、`tests/` の説明を直す。

### Task 4: 完了基準の確認

- [ ] spec の完了基準 1 から 7 を command で確かめ、`feature_list.json` に evidence を書く。8 は人間に頼む。

完了基準 3 は、repo root で次の script を `python3` に渡して確かめる。
main の旧い file と新しい file の test 関数を spec の rename 表で対応づけ、本体の `ast.dump` を比べる。

```python
"""Compare test function bodies between main and the working tree via ast.dump."""
import ast, re, subprocess, sys
from pathlib import Path
spec = Path("docs/superpowers/specs/2026-12-04-unit-test-rules-design.md").read_text()
rows = re.findall(r"^\| (parse|pipeline) \| `(\w+)` \| `(\w+)` \| (?:`(\w+)`|\(変更なし\)) \|", spec, re.M)
def funcs(src):
    out = {}
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_"):
            out[n.name] = n
    return out
ok = 0
for kind in ("parse", "pipeline"):
    old = funcs(subprocess.run(["git", "show", f"main:tests/test_money_forward_{kind}.py"], capture_output=True, text=True, check=True).stdout)
    new = funcs(Path(f"tests/ingestion/test_money_forward_{kind}.py").read_text())
    for k, cls, o, n in rows:
        if k != kind: continue
        n = n or o
        same = [ast.dump(s) for s in old[o].body] == [ast.dump(s) for s in new[n].body]
        print(("OK  " if same else "DIFF"), f"{cls}::{n}")
        ok += same
print(f"{ok}/{len(rows)} bodies identical")
sys.exit(0 if ok == len(rows) == 27 else 1)
```

- [ ] `bash init.sh` が exit 0 で終わることを確かめる。
