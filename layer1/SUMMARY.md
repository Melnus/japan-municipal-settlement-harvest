# Layer 1 Parquet — verification summary (2026-12-10)

Conversion of the Layer 1 settlement-card JSON (data/FY2020–FY2024,
235 files) to Parquet under the all-layers-Parquet unification.
Source JSON is the canonical copy and was not modified.

## Layout

Per year `FY<year>/`: `FY<year>-layer1-bodies.parquet` (identity +
source file + per-record SHA256), `-columns.parquet` (field
dictionary), `-cells.parquet` (all remaining fields, losslessly
flattened with per-cell type tags), and `index/` (body index, meta,
stage-1/2 result, stage-3 result).

## Results

- Records: 8,705 (1,741 × FY2020–FY2024). Duplicate codes 0; all
  codes 6-digit strings.
- Size: JSON 19,216,124 bytes → Parquet 2,217,828 bytes (11.5%).
  15 Parquet files.
- Stage 1 validation census, as recorded in the source and preserved
  exactly after conversion: pass 8,699 / fail 2 (Iga FY2023, FY2024 —
  revenue_total_ok=false) / unverified 4 (revenue_total_ok=null).
- Stage 2: every record reconstructed from Parquet and strictly
  deep-compared (types included): 454,236 leaf values compared
  (419,416 cells + body fields), mismatches 0. Per-record SHA256 of
  the reconstruction matches the bodies table for all records.
- Stage 3: Layer 1 codes ↔ Layer 1.5 main municipalities
  (org_type_code not in 6/7): 1,741 / 1,741 matched in every year,
  no codes on either side only.

Per-year detail: `FY<year>/index/FY<year>-layer1-result.json`,
`FY<year>-layer1-stage3.json`; narrative log in CONVERSION_LOG.md.
Routine: `src/layer1_parquet_convert.py`, `src/parquet_common.py`,
`src/layer12_parquet_stage3.py`.
