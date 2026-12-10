# secret と実データの CSV の混入を commit で止める設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-11) |
| 作成日 | 2026-12-11 |
| 規模 | 小さな変更 (1 branch) |
| feature | `secret-scan` |
| 関連文書 | [Issue #32](https://github.com/soonraah/dozou/issues/32) / [betterleaks](https://github.com/betterleaks/betterleaks) |

## 目的

repository の visibility を検討したとき、secret と実データの混入を止める仕組みがないと分かった (Issue #32)。
dozou は家計のデータを扱い、今後は健康のデータなども扱う。
誤って commit すると、public では即座に公開され、history から消すのも難しい。
visibility に関係なく、commit の時点で混入を止める。

## 目標と非目標

目標は次のとおりである。

- token や key などの secret を含む commit を、betterleaks で止める。
- `tests/fixtures/` の外にある `.csv` を含む commit を止める。

次のものは対象にしない。

- GitHub の側の check (CI、push protection)。
- `git commit --no-verify` による回避への対策。
- CSV 以外の形式 (JSON、FIT など) の実データの check。
- betterleaks の version の固定。

反目標は次のとおりである。

- 検出した secret を外部の API に送る。betterleaks の `--validation` は使わない。
- 検出した secret を log や出力にそのまま出す。`--redact` を付ける。

## Approaches

### CSV の check で何を拒否するか

- **A. `tests/fixtures/` の外の `.csv` をすべて拒否する (採用)**: 今の repo には fixture 以外の CSV がない。browser が付ける `... (1).csv` のような名前の揺れや、今後のデータソースの CSV も止まる。正当な CSV を置くときは例外を足す必要がある。
- B. MoneyForward の export の file 名のパターンだけを拒否する: 対象は狭いが、名前が揺れると素通りする。

本人が A を選んだ (2026-12-11)。

### betterleaks の install と hook

- **A. brew で install し、公式の `betterleaks-system` と同じ `language: system` の hook にする (採用)**: 今の hook と同じく network なしで動き、sandbox の中の agent でも追加の設定が要らない。version は固定しない。
- B. 公式の `language: golang` の hook で rev を固定する: version は固定できるが、初回に pre-commit が Go の toolchain の download と build をするので network が要る。この machine に Go はない。

本人が A を選んだ (2026-12-11)。

## 設計

### pre-commit (`.pre-commit-config.yaml`)

`local` の repo に hook を 2 つ足す。

- `betterleaks`: brew の version (v1.10.1) の tag にある公式の `betterleaks-system` と同じ entry `betterleaks git --pre-commit --redact --staged --verbose` にする。`language: system`、`pass_filenames: false`。
  公式の default branch の entry (`betterleaks stdin --git-diff`) は v2 の rc 向けで、v1.10.1 には `--git-diff` がない (実装中に判明、2026-12-11)。
- `reject-data-csv`: pre-commit に組み込みの `language: fail` を使い、code は書かない。`files: (?i)\.csv$`、`exclude: ^tests/fixtures/`。message には、実データを commit しないことと、fixture は `tests/fixtures/` に置くことを書く。

先頭の comment「All hooks run tools pinned in uv.lock, so they work without network access.」を、betterleaks だけは brew で入れることが分かるように直す。

### 既存の gitleaks の hook

spec を commit したとき、`.git/hooks/pre-commit.legacy` が `gitleaks git --staged --redact` (brew の gitleaks 8.30.1) を実行していると分かった。
2026-11-23 の Claude Code の security の作業で入れたもので、pre-commit が既存の hook を `.legacy` として残し、自分の hook の前に呼んでいる。
`.git/hooks` は repo に入らないので、clone し直すと消える。

betterleaks の hook を入れた後に、この legacy hook を削除する (本人の判断、2026-12-11)。
同じ scan を 2 回走らせず、secret scan を repo の設定の 1 か所にまとめるためである。
sandbox は `.git/hooks` への書き込みを拒むので、`rm .git/hooks/pre-commit.legacy` は人間が行う。
`brew uninstall gitleaks` をするかは本人に任せる。

### 文書

- README の準備の手順に `brew install betterleaks` を足す。
- AGENTS.md のプロジェクト構成の表の `.pre-commit-config.yaml` の行に、betterleaks と CSV の check を足す。

### test

- `reject-data-csv` は pytest で確かめる。一時的な git repo に `.pre-commit-config.yaml` を写し、`pre-commit run reject-data-csv --files ...` の exit code を見る。書き方の細部は builder に任せる。
- betterleaks の hook は、brew の binary に依存するので pytest にはしない。command で確かめ、evidence に書く。

## 完了基準

1. `reject-data-csv` は、`tests/fixtures/` の外にある `.csv` (repo の root、下の階層、拡張子が大文字の `.CSV`) を拒否し、`tests/fixtures/` の下の `.csv` を通す (pytest)。
2. `.git/hooks/pre-commit.legacy` を削除した後で、架空の secret を staged にすると、betterleaks の hook が失敗し、出力に secret の値が出ない (command)。
3. 今の tree と git history を `betterleaks git .` で scan して、検出がない (command)。
4. README に `brew install betterleaks` があり、AGENTS.md の表に 2 つの hook が載っている。pymarkdown が通る。
5. `bash init.sh` が exit 0 で終わる。
