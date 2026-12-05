# データパイプラインの方針

| 項目 | 内容 |
|---|---|
| ステータス | 暫定 (戦略テストの期間) |
| 作成日 | 2026-12-05 |
| 最終更新日 | 2026-12-05 |
| 適用範囲 | dozou のデータを動かすすべての処理 (dlt の取り込み、dbt の変換、今後の定期実行と受け渡し) |
| 関連文書 | [data-modeling.md](data-modeling.md) / [03-refinement.md](../strategies/personal-data-platform/03-refinement.md) |

## この文書の位置づけ

dozou のパイプラインを、どう実行し、失敗したらどう戻すかを決める。
pipeline や dbt の model を書く agent と人間は、この文書に従う。
データをどの層にどんな形で置くかは [data-modeling.md](data-modeling.md) で決める。

戦略テストでは、運用の手間を月 1 時間以内に収められるかを指標 C で確かめている。
失敗したときに手で状態を直す作業は、この時間を食う。
そのため、再実行するだけで正しい状態に戻ることを、パイプラインの前提にする。

ステータスと最終更新日の運用は、[data-modeling.md](data-modeling.md) と同じである。

## 冪等性

パイプラインのすべての処理は **冪等** にする。
冪等とは、同じ入力で何度実行しても、結果が 1 回実行したときと同じになることを指す。
例えば、ある月の CSV を取り込んだあとに同じ CSV をもう一度取り込んでも、行が重複したり値が変わったりしない。

冪等であれば、次の運用ができる。

- 途中で失敗したら、原因を直して同じ command を再実行する。失敗した run が残した中途半端な結果を、手で消す必要がない。
- どこまで処理が済んだか分からないときも、最初から実行し直せばよい。
- 過去の月を取り込み直す (backfill) ときも、同じ command にその月の入力を渡せばよい。

### 結果が同じとみなす範囲

比べるのは、業務の列 (元データに由来する列と、そこから決まる列) である。
dlt が各行に付ける `_dlt_load_id` と `_dlt_id`、`_dlt_loads` table は、実行ごとに変わるので比べない。

そのため、業務の列に実行のたびに変わる値を入れない。
取り込み日時は列として足さず、`_dlt_load_id` と `_dlt_loads` の `inserted_at` から引く ([mf-csv-ingest の spec](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) と同じ判断)。

### 冪等性と再現性の違い

冪等であっても、最新の入力だけから同じ結果を作り直せるとは限らない。

MoneyForward の資産推移では、MoneyForward の側で古い日次の行が消える。
bronze はこれらの行を残すので、bronze の行は過去の export を重ねた結果である。
同じ export を何度取り込んでも結果は変わらないが、bronze を消して最新の export だけを取り込むと、過去の日次の行は戻らない。

このように、bronze が入力の履歴に依存する source では、bronze を消して作り直す運用はできない。
その source の bronze は backup の対象にする。
silver 以降は bronze から作り直せるので、backup がなくても失われない。

## dlt での実現

dlt の resource は、`write_disposition` を次のどちらかにする。

| `write_disposition` | 使う場面 |
|---|---|
| `merge` | key で行を特定できる。既存の行を上書きし、必要なら範囲 (`merge_key`) ごと入れ替える |
| `replace` | 毎回、入力が全量である。table を入力で置き換える |

`append` は使わない。
同じ入力を 2 回取り込むと、行が重複するためである。
append でしか取り込めない source が出てきたら、そのときに扱いを決める。

`merge` では、元データの中で行を一意に決める key を `primary_key` にする。
元データで行が消えたら bronze からも消すべき source では、入れ替える範囲を `merge_key` にする (MoneyForward の家計簿では、file の対象の月)。

検証は、load を始める前に済ませる。
入力の一部が不正なら、どの table にも書く前に run を失敗させる。
こうすると、失敗した run は bronze を変えないので、再実行の前に後片付けが要らない。

## dbt での実現

[data-modeling.md](data-modeling.md) の既定では、model は view か table であり、実行のたびに入力から作り直される。
この 2 つは、入力が同じなら結果も同じになる。

incremental の model を作るときは、次を満たす。

- `unique_key` を設定し、同じ期間を流し直しても行が重複しないようにする。
- 新しく処理する範囲を決める条件 (`is_incremental()` の中の filter) は、すでに処理した範囲とわずかに重なってもよい。重なった行は `unique_key` で上書きされるので、取りこぼすより安全である。
- `dbt build --full-refresh` で最初から作り直した結果と、incremental で積み上げた結果が一致する。

model の出力に、実行のたびに変わる値 (`current_timestamp`、乱数、`_dlt_load_id`) を入れない。

## 確かめ方

新しい pipeline や model を作る feature の spec では、冪等性を完了基準に入れる。
形は、[mf-csv-ingest の完了基準](../superpowers/specs/2026-12-02-mf-csv-ingest-design.md) の 2.2 にならう。

- 同じ入力で 2 回実行し、業務の列の行数と値が変わらないことを test で確かめる。
- 失敗させる条件があるときは、失敗した run の前後で table の行数と値が変わらないことを確かめる。

## 未確定のこと

- dlt の `ducklake` destination で、複数の table への load が途中で失敗したときに、一部の table だけが更新された状態で残るか。残る場合、再実行までの間に dbt が中途半端な bronze を読みうる。
- load が途中で失敗した run を再実行したとき、dlt が未完了の load package をどう扱うか。
- dbt-duckdb が DuckLake に table を作り直すとき、作り直しの途中で失敗すると、古い table が消えた状態で残るか。
- GitHub Actions と S3 を使う定期実行での、再実行の手順。その feature を作るときに決める。
