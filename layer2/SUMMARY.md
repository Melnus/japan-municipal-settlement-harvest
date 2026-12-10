# Layer 2 Parquet — verification summary (2026-12-10)

Conversion of the Layer 2 settlement-book JSON (layer2/, FY2024,
14 bodies × data + validation documents) to Parquet under the
all-layers-Parquet unification. Source JSON is the canonical copy
and was not modified.

## Layout

`FY2024/`: `FY2024-layer2-bodies.parquet`, `-nodes.parquet` (the
kan/kou/moku/setsu trees of expenditure and revenue, one row per
node with its index path), `-cells.parquet` (all non-tree content —
source, printed_totals, parse_problems, parse_problems_summary, and
the validation documents' content under doc_kind='validation'),
`-validation-bodies.parquet`, `-columns.parquet`, and `index/`.

## Results

- Bodies 14; nodes 25,318 (expenditure: kan 181 / kou 510 /
  moku 1,813 / setsu 15,855; revenue: kan 341 / kou 602 /
  moku 1,759 / setsu 4,257); cells 5,703.
- Size: JSON 5,861,248 bytes → Parquet 579,609 bytes (9.9%).
  5 Parquet files.
- Stage 1 cross-checks against the validation documents: node
  counts per level/side match for all 14 bodies; parse_problems
  totals match parse_problems_summary; expenditure moku spent sums
  equal the validation parsed sums; validation results: pass × 14.
- Stage 2: all 28 documents reconstructed from Parquet and strictly
  deep-compared (types included): 181,003 leaf values compared,
  mismatches 0.
- Stage 3: Layer 2 codes ↔ Layer 1 FY2024 codes: 14 / 14 matched.

## Recorded source-data property (not a conversion issue)

For all 14 bodies, the JSON tree's revenue moku collected_yen sum
is below the validation document's parsed_sum_yen. The validation
figure derives from the kou-level printed totals in its internal
QA (e.g. Kashiwa: tree sum ¥175,594,266,737 vs validation
¥179,653,976,956; 14 of 43 kou differ). Both figures are recorded
per body in the stage-1 result (`crosschecks`); neither is
corrected. Losslessness of the conversion itself is established
by stage 2 above.

Detail: `FY2024/index/FY2024-layer2-result.json`,
`FY2024-layer2-stage3.json`; narrative log in CONVERSION_LOG.md
(the log also keeps the first run's stage-2 failure — a tree
rebuild bug in the converter, fixed and re-run — on record).
Routine: `src/layer2_parquet_convert.py`, `src/parquet_common.py`,
`src/layer12_parquet_stage3.py`.
