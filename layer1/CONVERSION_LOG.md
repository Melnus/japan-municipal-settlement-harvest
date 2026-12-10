# Layer 1 Parquet conversion log

## FY2024 — 2026-12-10T03:22:13.184700

- Source: 47 files, 3,852,194 bytes (data/FY2024-settlement_*.json), never modified.
- Stage 1: records 1741, duplicate codes 0, codes all 6-digit strings: True; validation census {'pass': 1738, 'unverified': 2, 'fail': 1}; cells 83916, distinct field paths 104; value types {'int': 54383, 'float': 7309, 'null': 9693, 'str': 5569, 'bool': 6962}.
- Parquet: {'FY2024-layer1-bodies.parquet': 83512, 'FY2024-layer1-columns.parquet': 2755, 'FY2024-layer1-cells.parquet': 361592}.
- Stage 2: records compared 1741, cells compared 90880, mismatches 0; validation census preserved: True.

## FY2020 — 2026-12-10T03:22:17.047868

- Source: 47 files, 3,840,199 bytes (data/FY2020-settlement_*.json), never modified.
- Stage 1: records 1741, duplicate codes 0, codes all 6-digit strings: True; validation census {'pass': 1741}; cells 83857, distinct field paths 60; value types {'int': 54714, 'float': 7501, 'null': 9166, 'str': 5512, 'bool': 6964}.
- Parquet: {'FY2020-layer1-bodies.parquet': 83481, 'FY2020-layer1-columns.parquet': 2367, 'FY2020-layer1-cells.parquet': 357018}.
- Stage 2: records compared 1741, cells compared 90821, mismatches 0; validation census preserved: True.

## FY2021 — 2026-12-10T03:22:18.414759

- Source: 47 files, 3,838,699 bytes (data/FY2021-settlement_*.json), never modified.
- Stage 1: records 1741, duplicate codes 0, codes all 6-digit strings: True; validation census {'pass': 1740, 'unverified': 1}; cells 83866, distinct field paths 64; value types {'int': 54467, 'float': 7467, 'null': 9447, 'str': 5522, 'bool': 6963}.
- Parquet: {'FY2021-layer1-bodies.parquet': 83667, 'FY2021-layer1-columns.parquet': 2422, 'FY2021-layer1-cells.parquet': 356615}.
- Stage 2: records compared 1741, cells compared 90830, mismatches 0; validation census preserved: True.

## FY2022 — 2026-12-10T03:22:19.603802

- Source: 47 files, 3,842,264 bytes (data/FY2022-settlement_*.json), never modified.
- Stage 1: records 1741, duplicate codes 0, codes all 6-digit strings: True; validation census {'pass': 1741}; cells 83890, distinct field paths 64; value types {'int': 54377, 'float': 7391, 'null': 9616, 'str': 5542, 'bool': 6964}.
- Parquet: {'FY2022-layer1-bodies.parquet': 83534, 'FY2022-layer1-columns.parquet': 2405, 'FY2022-layer1-cells.parquet': 355381}.
- Stage 2: records compared 1741, cells compared 90854, mismatches 0; validation census preserved: True.

## FY2023 — 2026-12-10T03:22:20.721940

- Source: 47 files, 3,842,768 bytes (data/FY2023-settlement_*.json), never modified.
- Stage 1: records 1741, duplicate codes 0, codes all 6-digit strings: True; validation census {'pass': 1739, 'fail': 1, 'unverified': 1}; cells 83887, distinct field paths 66; value types {'int': 54466, 'float': 7322, 'null': 9597, 'str': 5539, 'bool': 6963}.
- Parquet: {'FY2023-layer1-bodies.parquet': 83879, 'FY2023-layer1-columns.parquet': 2475, 'FY2023-layer1-cells.parquet': 356725}.
- Stage 2: records compared 1741, cells compared 90851, mismatches 0; validation census preserved: True.

## Stage 3 — joins (2026-12-10)

- Layer 1 codes <-> Layer 1.5 main municipalities (org_type_code not in 6/7): FY2020-FY2024 each matched 1,741 / 1,741, only-in-either-side 0.
- Per-year detail: index/FY<year>-layer1-stage3.json.

