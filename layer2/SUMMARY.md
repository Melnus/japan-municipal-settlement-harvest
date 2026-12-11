# Layer 2 Parquet — verification summary (2026-12-11)

Conversion of the Layer 2 settlement-book JSON (layer2/, FY2024,
60 bodies × data + validation documents) to Parquet. Source JSON is
the canonical copy and was not modified. This replaces the 14-body
set published 2026-12-10 (see CHANGELOG.md).

## Layout

`FY2024/`: `FY2024-layer2-bodies.parquet`, `-nodes.parquet` (the
kan/kou/moku/setsu trees of expenditure and revenue, one row per
node with its index path), `-cells.parquet` (all non-tree content —
source, printed_totals, parse_problems, parse_problems_summary where
present, and the validation documents' content under
doc_kind='validation'), `-validation-bodies.parquet`,
`-columns.parquet`, and `index/`.

## Results

- Bodies 60 (about 8.10% of national FY2024 expenditure, Layer 1
  ordinary-account basis); nodes 99,769 (expenditure: kan 745 /
  kou 2,085 / moku 7,609 / setsu 64,441; revenue: kan 1,361 /
  kou 2,527 / moku 6,883 / setsu 14,118); cells 28,429.
- Size: JSON 23,146,017 bytes → Parquet 2,060,573 bytes (8.9%).
  5 Parquet files.
- Stage 1 cross-checks against the validation documents: node
  counts per level/side match for all 60 bodies; expenditure moku
  spent sums equal the validation parsed sums for all 60;
  parse_problems totals match parse_problems_summary where that
  summary is present (14 of 60 bodies; the field is absent in the
  other 46 and recorded as such); validation results: pass × 60.
- Stage 2: all 120 documents reconstructed from Parquet and
  strictly deep-compared (types included): 715,104 cells compared,
  mismatches 0.
- Stage 3: Layer 2 codes ↔ Layer 1 FY2024 codes: 60 / 60 matched.

## Recorded source-data property (not a conversion issue)

For all 60 bodies, the JSON tree's revenue moku collected_yen sum
is below the validation document's parsed_sum_yen. The validation
figure derives from the kou-level printed totals in its internal
QA. Both figures are recorded per body in the stage-1 result
(`crosschecks`); neither is corrected. Losslessness of the
conversion itself is established by stage 2 above.

## Name-recovery note

Inazawa City and Koganei City were recovered via the CID glyph map
of their settlement-book PDFs. Amounts and hierarchy are fixed by
to-the-yen agreement with the printed totals, but low-frequency
moku/setsu names may contain similar-glyph substitutions.

Detail: `FY2024/index/FY2024-layer2-result.json`,
`FY2024-layer2-stage3.json`; narrative log in CONVERSION_LOG.md.
Routine: `src/layer2_parquet_convert.py`, `src/parquet_common.py`,
`src/layer12_parquet_stage3.py`.
