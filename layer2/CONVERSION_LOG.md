# Layer 2 Parquet conversion log

## FY2024 — 2026-12-10T03:22:59.457432

- Source: 14 data + 14 validation files, 5,861,248 bytes (layer2/), never modified.
- Stage 1: bodies 14, nodes 25318 {'expenditure/kan': 181, 'expenditure/kou': 510, 'expenditure/moku': 1813, 'expenditure/setsu': 15855, 'revenue/kan': 341, 'revenue/kou': 602, 'revenue/moku': 1759, 'revenue/setsu': 4257}, cells 5703; validation results {'pass': 14}; cross-checks vs validation documents all match: False; problems [].
- Parquet: {'FY2024-layer2-bodies.parquet': 4835, 'FY2024-layer2-nodes.parquet': 511737, 'FY2024-layer2-cells.parquet': 44050, 'FY2024-layer2-validation-bodies.parquet': 5075, 'FY2024-layer2-columns.parquet': 13912}.
- Stage 2: documents compared 28, cells compared 5899, nodes compared 25318, mismatches 28.

## FY2024 — 2026-12-10T03:24:17.589322

- Source: 14 data + 14 validation files, 5,861,248 bytes (layer2/), never modified.
- Stage 1: bodies 14, nodes 25318 {'expenditure/kan': 181, 'expenditure/kou': 510, 'expenditure/moku': 1813, 'expenditure/setsu': 15855, 'revenue/kan': 341, 'revenue/kou': 602, 'revenue/moku': 1759, 'revenue/setsu': 4257}, cells 5703; validation results {'pass': 14}; cross-checks vs validation documents all match: True; problems []. Revenue tree sums do not reproduce the validation parsed sums in the source data (recorded per body, uncorrected; see result JSON's revenue_tree_sum_note).
- Parquet: {'FY2024-layer2-bodies.parquet': 4835, 'FY2024-layer2-nodes.parquet': 511737, 'FY2024-layer2-cells.parquet': 44050, 'FY2024-layer2-validation-bodies.parquet': 5075, 'FY2024-layer2-columns.parquet': 13912}.
- Stage 2: documents compared 28, cells compared 181003, nodes compared 25318, mismatches 0.

## Stage 3 — joins (2026-12-10)

- Layer 2 codes (14) <-> Layer 1 FY2024 codes: matched 14 / 14, only-in-Layer-2 0.
- Detail: index/FY2024-layer2-stage3.json.

