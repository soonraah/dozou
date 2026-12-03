# pytest の rules

pytest の test を書くとき、直すときは、次に従う。
dbt の unit test など、pytest 以外の test には適用しない。
背景と理由は `docs/superpowers/specs/2026-12-04-pytest-rules-design.md` にある。

## file の置き方

- test file は、`tests/` の下に source の directory の階層を写して置く。`ingestion/money_forward.py` の test は `tests/ingestion/` に置く。
- file 名は `test_<module>_<観点>.py` とする。観点は、純粋な関数の test (`parse`)、pipeline の実行の test (`pipeline`) などである。
- test の directory には `__init__.py` を置かない。置くと、`tests/ingestion/` が本物の `ingestion` package を隠すおそれがある。
- 架空の値の入力 file は `tests/fixtures/<source>/` に置く。

## class

- test は常に class でまとめる。class 名は `Test<Subject>` とし、`<Subject>` は test の対象 (関数、pipeline の run など) である (`TestClassifyFile`、`TestRun`)。
- 関数名では主語を繰り返さない。

## fixture、helper、定数の置き場所

- pytest の fixture は `conftest.py` に置く。すべての test に効くものは `tests/conftest.py`、特定の source のものはその directory の `conftest.py` に置く。
- 複数の file で使う定数と helper は、同じ directory の共通の module (`tests/ingestion/money_forward_helpers.py`) に置き、import する。
- 1 つの test file でしか使わない定数と helper は、その file の先頭に置く。
- 同じ定数や helper を複数の file に書かない。

## test file の中の並べ方

1. module docstring。何を test するかを書く。
2. import。
3. 定数。
4. helper。
5. test の class。

class の中では、`criterion` marker を付けた test を先に、spec ごとに完了基準の順に並べ、marker のない test をその後に並べる。

## 関数名

- 形式は `test_<BEHAVIOR>[_when_<CONDITION>]` とする。
- `<BEHAVIOR>` は、class の対象を主語にした動詞句で書き、三人称単数の動詞で始める (`rejects_...`、`loads_...`、`fails_without_loading`)。
- `_when_<CONDITION>` は、前提の条件があるときだけ付ける。
- `it_should` は付けない。
- 完了基準の番号を名前に入れない。spec との対応は `criterion` marker で表す。
- `def` の行 (字下げと `self` を含む) が black の行長 (`pyproject.toml` の `[tool.black]` の `line-length`) を超えない長さにする。

例: `TestRun::test_fails_without_loading_when_a_date_is_outside_the_month`

## 完了基準との対応

- spec の完了基準そのものを確かめる test には、`@pytest.mark.criterion("<feature id>", "<番号>")` を付ける。`<feature id>` は `feature_list.json` の `id` で、spec の path はそこから引ける。
- 1 つの test が複数の完了基準を確かめるときは、marker を重ねて付ける。1 つの完了基準を複数の test で確かめてもよい。
- 完了基準の前提になる規則を確かめる補助的な test (純粋な関数の test など) には付けない。
- 後の feature で振る舞いが変わったときは、関数名ではなく marker を付け替えるか足す。古い spec の marker を外すかどうかは、その振る舞いがまだ古い完了基準を満たすかで決める。
- marker は `pyproject.toml` に登録してあり、`--strict-markers` で登録していない marker は error になる。新しい marker を使うときは登録する。

## 1 つの test で確かめること

- 1 つの test では 1 つの振る舞いを確かめる。その振る舞いを確かめるための assert は複数あってよい。
- 入力だけが違う case は `pytest.mark.parametrize` にまとめ、各 case に何が違うのかを comment で書く。

## Given / When / Then

- すべての test の本体を `# Given`、`# When`、`# Then` の comment で区切る。短い test にも付ける。
- 準備がない test では `# Given` を省く。
- 実行と確認が 1 つの文にまとまる場合 (`assert f(x) == y`、`with pytest.raises(...): f(x)`) は、その文の前に `# When / Then` と書く。
- 前提を作るための実行 (例: 取り込み直しの test の最初の `load`) は Given に含める。
- 区切りの comment の前には空行を入れる (本体の先頭を除く)。

## 失敗の確かめ方

- 例外は `pytest.raises(<型>, match=...)` で、型と message の両方を確かめる。
- 失敗したときに状態が変わらないことを、振る舞いの一部として確かめる (lake の行数と値が run の前後で同じ、lake の directory が作られない)。

## 独立性と外部への依存

- 各 test は function scope の `tmp_path` の下だけに書き、他の test の結果と実行の順序に依存しない。
- network、実データ (`tmp/data/`、`~/.local/share/dozou/`)、`.dlt/secrets.toml` に触れない。
- dlt の telemetry は test 中も止める (`tests/conftest.py` の autouse fixture)。
- dlt、DuckDB、DuckLake は mock せず、`tmp_path` に本物を作って動かす。mock は network や cloud (S3 など) に限る。
- 検証や変換の規則は純粋な関数の test で確かめ、pipeline の test は load の振る舞い (書き込み、削除の伝播、失敗時に変わらないこと) に絞る。

## fixture の入力

- 入力は `tests/fixtures/` の架空の値で作る。実データを写さない。
- 変形した入力 (列を足す、値を変える、行を消す) は、test の中で fixture から helper (`edit`、`rewrite`、`drop_line`) で作る。変形した file を fixture として増やさない。
