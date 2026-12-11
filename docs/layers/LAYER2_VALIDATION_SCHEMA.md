# 第2層 検証ファイル統一スキーマ（layer2-validation/1.0）

第2層の各団体の検証ファイル（`layer2/FY2024-layer2_<団体>_validation.json`）の書式定義です。

確定14団体の検証ファイルは、当初、柏市パイロット形式（項・款ごとの対照リストを持つ明細形式）と、バッチ1〜4形式（集計値のみの要約形式）の2系統が混在していました。2026-12-07 の修正で、全14団体を本スキーマに統一しました。**検証数値そのものは変更していません**（キー名の統一と構造の再配置のみ）。正規化前の検証ファイルは作業場の `backup_pre_validation_unify/` に保管し、正規化は `src/layer2_normalize_validation.py` で再現できます。

## フィールド定義

| フィールド | 内容 |
|---|---|
| `schema_version` | `"layer2-validation/1.0"` |
| `municipality` / `municipality_code` / `prefecture` | 団体名・団体コード（6桁）・都道府県名 |
| `fiscal_year` / `account` / `unit` | 年度（2024）／会計（一般会計）／金額単位（yen） |
| `result` | `"pass"` または `"fail"`。歳入・歳出の両方で `ok` のとき pass |
| `checks.expenditure` / `checks.revenue` | 歳出・歳入それぞれの検算結果（下記） |
| `layer1_reference` | 第1層（普通会計）の参考値と注記。基盤差があるため一致は期待しない |
| `detail_level` | `"summary"`（集計値のみ）または `"full"`（項・款ごとの対照リストを `detail` に保持） |
| `detail` | detail_level が full の場合のみ。元の検証ファイルの明細を原形のまま保持 |
| `source_format` | 正規化前の形式（`"batch"` または `"pilot"`） |
| `normalized_note` | 正規化の経緯メモ |

### checks.<expenditure|revenue> の内訳

| フィールド | 内容 |
|---|---|
| `ok` | その区分の検算が全て一致したか |
| `counts.kan` / `counts.kou` / `counts.moku` / `counts.setsu` | 款・項・目・節の件数 |
| `counts.moku_with_setsu` | 節を持つ目の件数。元の検証に無い場合は null |
| `mismatch_count` | 不一致件数（確定団体は全て 0） |
| `mismatches` | 不一致の明細（確定団体は空） |
| `grand_total.parsed_sum_yen` | 解析側の款合計（円） |
| `grand_total.printed_total_yen` | 決算書の印刷合計（円） |
| `grand_total.diff_yen` | 両者の差（確定団体は 0） |
| `coverage.setsu_total_yen` | 節金額の合計（円） |
| `coverage.total_yen` | 印刷合計（円）。`grand_total.printed_total_yen` と同値 |
| `coverage.setsu_coverage_pct` | 節カバー率（%） |

## 運用ルール

- 今後第2層に団体を追加する際は、本スキーマで検証ファイルを出力する。
- 検証数値の意味は変えない。書式を変える必要が生じたら `schema_version` を上げ、移行スクリプトと旧版の保管をセットで行う。
