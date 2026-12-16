# Layer 2 Parquet — verification summary (2026-12-11; revenue cross-check corrected 2026-12-16)

Conversion of the Layer 2 settlement-book JSON (layer2/, FY2024,
114 bodies × data + validation documents) to Parquet. Source JSON is
the canonical copy and was not modified. This replaces the 60-body
set published earlier on 2026-12-11 (see CHANGELOG.md); the source
files and record hashes of those 60 bodies are unchanged.

## Layout

`FY2024/`: `FY2024-layer2-bodies.parquet`, `-nodes.parquet` (the
kan/kou/moku/setsu trees of expenditure and revenue, one row per
node with its index path), `-cells.parquet` (all non-tree content —
source, printed_totals, parse_problems, parse_problems_summary where
present, node_extra where present, and the validation documents'
content under doc_kind='validation'), `-validation-bodies.parquet`,
`-columns.parquet`, and `index/`.

Three bodies （足立区・相模原市・静岡市） carry amounts and page
numbers on kan/kou nodes as well as moku/setsu; those extra node
fields are preserved losslessly in cells.parquet under
`node_extra.<side>.<path with _ for />.<field>`.

## Results

- Bodies 114 (about 29.82% of national FY2024 expenditure, Layer 1
  ordinary-account basis); nodes 193,624 (expenditure: kan 1,433 /
  kou 4,060 / moku 14,513 / setsu 120,965; revenue: kan 2,572 /
  kou 4,846 / moku 13,446 / setsu 31,789); cells 34,848.
- Size: JSON 44,512,696 bytes → Parquet 3,903,568 bytes (8.8%).
  5 Parquet files.
- Stage 1 cross-checks against the validation documents: node
  counts per level/side match for all 114 bodies; expenditure moku
  spent sums equal the validation parsed sums for all 114;
  parse_problems totals match parse_problems_summary where that
  summary is present (14 of 114 bodies; the field is absent in the
  other 100 and recorded as such; in 3 bodies parse_problems itself
  is a plain empty list rather than the usual per-side dict, also
  recorded); validation results: pass × 114.
- Stage 2: all 228 documents reconstructed from Parquet and
  strictly deep-compared (types included): 1,372,566 cells compared,
  mismatches 0.
- Stage 3: Layer 2 codes ↔ Layer 1 FY2024 codes: 114 / 114 matched.

## Revenue cross-check (corrected 2026-12-16)

Until 2026-12-16 this summary reported that for 111 of the 114
bodies the JSON tree's revenue moku collected_yen sum differed
from the validation document's parsed_sum_yen. That was a
comparison error in the converter, not a data defect: the
validation parsed_sum is on the assessed_yen (調定額） basis, and
the check wrongly compared collected_yen （収入済額） against it.

Corrected check (moku assessed_yen sum vs validation
parsed_sum_yen): 112 of 114 bodies match exactly. The two
exceptions are Shizuoka City and Sagamihara City, whose
validation parsed_sum is on the collected_yen basis instead and
equals their moku collected_yen sum (Shizuoka: assessed
388,673,295,816 / collected = validation 387,089,852,388;
Sagamihara: assessed 366,524,856,885 / collected = validation
359,794,590,156). Both sums are recorded per body in the stage-1
result (`crosschecks`); neither is corrected. The Parquet data
itself is unchanged by this fix (all five files byte-identical;
stage 2 above re-verified 1,372,566 cells, mismatches 0).

## Name-recovery and provenance notes

The following bodies' moku/setsu names were recovered from the
glyph layer of their settlement-book PDFs (CID glyph map or
substitution-cipher text layer, transcribed and audited):
Inazawa City, Koganei City, Sapporo City, Sakai City, Itabashi
Ward, Takamatsu City, Nara City, Miyakonojo City, and Setagaya Ward
(digit glyphs). Amounts and hierarchy are fixed by to-the-yen
agreement with the printed totals, but low-frequency names may
contain similar-glyph substitutions or truncation as printed.

Provenance caveats: Toyohashi City's book was obtained as a cache
copy of the official URL (the official host presented a bot wall);
cover, contents and totals were cross-checked, but byte identity
with the official host is unverified. For Suita City and Miyakonojo
City the detail-book PDF is on the official domain but the linking
page was not pinned down.

Printed-source mismatches are recorded with both values in the
validation documents (`printed_mismatches`), never force-corrected:
Sendai City (¥27,321 in the tobacco-tax assessed amount), Shinagawa
Ward (¥340 between the detail book and the summary table), and
Ichikawa City (outstanding-amount offsets of ¥589,000 and
¥465,910, the refund-pending presentation convention).

Detail: `FY2024/index/FY2024-layer2-result.json`,
`FY2024-layer2-stage3.json`; narrative log in CONVERSION_LOG.md.
Routine: `src/parquet/layer2_parquet_convert.py`,
`src/parquet/parquet_common.py`, `src/parquet/layer12_parquet_stage3.py`.
