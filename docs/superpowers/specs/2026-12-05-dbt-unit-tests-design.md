# dbt unit test の設計

| 項目 | 内容 |
|---|---|
| ステータス | 承認済み (2026-12-05) |
| 作成日 | 2026-12-05 |
| 規模 | 小さな変更 (1 branch) |
| feature | `dbt-unit-tests` |
| 関連文書 | [2026-12-05-dbt-project-design.md](2026-12-05-dbt-project-design.md) / [dbt docs: Unit tests (v1.12)](https://docs.getdbt.com/docs/build/unit-tests?version=1.12) |

## 目的

sample の model に dbt の unit test を 1 つ置き、本番の model で真似できる置き方の型を決める (本人の指示、2026-12-05)。
unit test は `bash init.sh` で毎回実行する (本人の指示)。

## 目標と非目標

目標は次のとおりである。

- gold の `sample__fct_examples` に unit test を 1 つ置き、通す。model は変えない (本人が選択、2026-12-05)。
- unit test の置き方、書き方、名前の規則を決め、この spec に残す。
- `init.sh` で、使い捨ての lake に対して unit test を実行する。

次のものは対象にしない。

- silver の `sample__examples` の unit test。`ref` がなく `range()` だけなので、期待値に 100 行全部を書くことになり、unit test の対象に向かない。
- 実データの lake での `dbt build` から unit test を除外する設定 (`--exclude-resource-type unit_test`)。実データの lake で build を始める、最初の本番の model の feature で扱う。
- `.claude/rules/` に dbt の test の rules を置くこと。本番の model で unit test が増えてから決める。
- pytest から dbt の unit test を呼ぶこと。

反目標は次のとおりである。

- `init.sh` が実データの lake (`~/.local/share/dozou/`) を開く。
- `init.sh` が終わった後に、使い捨ての lake が残る。

## Approaches

本人の依頼で dbt Labs の推奨を調べた。
unit test の YAML は `model-paths` の下に置く必要があり、`tests/` には置けない。
file 名の決まりはなく、YAML は directory ごとに `_<dir>__<中身>.yml` とする推奨がある。

- **A. directory ごとに unit test 専用の file を置く (採用)**: `models/<層>/<domain>/_<domain>__unit_tests.yml`。命名の推奨に沿い、mock の行が増えても `_<domain>__models.yml` (説明と data test) が読みにくくならない。
- B. `_<domain>__models.yml` に `unit_tests:` を足す: file は増えないが、mock の行に説明と data test が埋もれる。
- C. project に 1 つの `models/unit_tests.yml`: 一覧しやすいが、`models/<層>/<domain>/` の規則から外れ、domain が増えると肥大化する。

本人が A を選んだ (2026-12-05)。

## 設計

### 置き方と書き方

```text
transformation/models/gold/sample/
  sample__fct_examples.sql
  _sample__models.yml       # 説明と data test (変えない)
  _sample__unit_tests.yml   # 追加
```

```yaml
unit_tests:
  - name: sample__fct_examples__keeps_every_example
    description: ...
    model: sample__fct_examples
    given:
      - input: ref('sample__examples')
        rows:
          - {example_id: 1, label: "example 1"}
          - {example_id: 2, label: "example 2"}
    expect:
      rows:
        - {example_id: 1, label: "example 1"}
        - {example_id: 2, label: "example 2"}
```

- 名前は `<model>__<振る舞い>` とする (私の判断)。dbt は unit test の名前を project 全体で一意にするよう求めるので、model 名を先に付ける。振る舞いは pytest の rules と同じく、model を主語にした三人称単数の動詞句で書く。
- `given` と `expect` は、inline の `dict` 形式で、確かめる振る舞いに要る列だけを書く (私の判断)。行が多くなったら CSV の fixture を `transformation/tests/fixtures/` (dbt が探す場所) に置く。pytest の `tests/fixtures/` とは別である。今回は使わない。
- 具体的な行と test 名は builder に任せる。

### init.sh での実行

dbt の unit test は、対象の model の親が lake にすでにあることを求める。
scratchpad の spike (2026-12-05) で、空の lake では `relation doesn't exist` で失敗し、`dbt run --empty` で親を 0 行で作った後には通ることを確かめた。

`init.sh` に step 6 を足す。

1. `tmp/` の下に使い捨ての directory を作り (`mktemp -d`)、`DOZOU_LAKE_DIR` に指定する。`trap` で終了時に消す。
2. `dbt run --empty` で全 model を 0 行で作る。
3. `dbt test --select test_type:unit` を実行する。

dbt は repo の root から `--project-dir transformation --profiles-dir transformation` を付けて実行する。
`target/` と `logs/` は `transformation/` の下 (git では無視される) にできるが、そのままにする (私の判断)。
`DOZOU_LAKE_DIR` は step 6 の中だけで export し、ほかの step には影響させない。

## 完了基準

1. `bash init.sh` が exit 0 で終わり、step 6 の出力に unit test の `PASS` が 1 件ある。
2. `transformation/models/gold/sample/_sample__unit_tests.yml` に unit test が 1 つあり、上の置き方と名前の規則に従っている。
3. unit test の期待値を壊すと (`expect` の行を 1 つ変える)、`bash init.sh` が exit 0 以外で終わる。確かめた後に元に戻す。
4. `bash init.sh` の後、`tmp/` の下に step 6 の lake が残っていない。
5. README.md の dbt の節に、unit test の置き方と実行の command を書いている。
