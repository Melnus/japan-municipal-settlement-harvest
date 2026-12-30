# Layer 2 Parquet — verification summary (2026-12-30)

Conversion of the Layer 2 settlement-book JSON (layer2/, FY2024,
209 bodies × data + validation documents) to Parquet. Source JSON is
the canonical copy and was not modified. This replaces the 193-body
set published on 2026-12-23 (see CHANGELOG.md). Unlike the previous
extension, the previously published 193 bodies are not value-identical
in the new Parquet: a retroactive audit applied source-confirmed
corrections to non-main fields and names (main-field values —
assessed_yen / spent_yen — are unchanged; see below).

All 301 design targets (277 bodies with population ≥100,000 plus 24
with anomalous fiscal indicators) have now been attempted
(2026-12-30): 209 confirmed and published here, 0 needing OCR (the
former OCR pool of 9 is fully confirmed), 88 whose detail books exist
but are not published online, and 4 unavailable. The 301 targets are
a selected layer of the 1,741 municipalities, not the national detail;
only the share denominator is national. Bodies not confirmed are not
included; absence of an online detail book is recorded as such, not
as non-existence.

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
`node_extra.<side>.<path with _ for />.<field>`. Takarazuka City
prints pages as "volume:page" strings; its nodes `page` column is
null and the original strings are preserved the same way under
`node_extra`.

## Results

- Bodies 209 (about 44.87% of national FY2024 expenditure, Layer 1
  ordinary-account basis; recomputed 2026-12-30 from Layer 1 totals:
  31,011,802,679 / 69,109,223,128 thousand yen); nodes 344,923
  (expenditure: kan 2,688 / kou 7,525 / moku 26,402 / setsu 215,938;
  revenue: kan 4,682 / kou 8,839 / moku 24,258 / setsu 54,591);
  cells 249,531.
- Size: JSON 84,861,500 bytes → Parquet 7,846,405 bytes (9.2%).
  5 Parquet files.
- Stage 1 cross-checks against the validation documents: node
  counts per level/side match for all 209 bodies; expenditure moku
  spent sums equal the validation parsed sums for all 209;
  parse_problems is a per-side dict in 147 bodies, a plain list in
  59, and absent in 3 — Higashihiroshima, Obihiro and Tottori, which
  also carry no printed_totals — all recorded as shapes;
  parse_problems_summary is present as a dict in 39 bodies and absent
  in the other 170, recorded as such; validation results: pass × 209.
- Stage 2: all 418 documents reconstructed from Parquet and
  strictly deep-compared (types included): 2,625,752 cells compared,
  mismatches 0.
- Stage 3: Layer 2 codes ↔ Layer 1 FY2024 codes: 209 / 209 matched.

## Revenue cross-check (corrected 2026-12-16)

Until 2026-12-16 this summary reported that for 111 of the 114
bodies the JSON tree's revenue moku collected_yen sum differed
from the validation document's parsed_sum_yen. That was a
comparison error in the converter, not a data defect: the
validation parsed_sum is on the assessed_yen （調定額） basis, and
the check wrongly compared collected_yen （収入済額） against it.

Revenue grand totals remain on mixed bases, annotated per body
rather than unified: assessed basis for 171 bodies, collected basis
for 38 (209 bodies, as annotated 2026-12-30). Both sums are recorded
per body in the stage-1 result (`crosschecks`); neither is corrected.
Mitaka City is collected-basis by source design (see below), so its
assessed and collected sums coincide. Akashi City prints no revenue
grand total (only the collected amount, ¥131,291,999,787); its
assessed moku sum is ¥135,906,794,419 and the printed-total
comparison is recorded as not applicable.

## Name-recovery and provenance notes

The following bodies' moku/setsu names were recovered from the
glyph layer of their settlement-book PDFs (CID glyph map or
substitution-cipher text layer, transcribed and audited):
Inazawa City, Koganei City, Sapporo City, Sakai City, Itabashi
Ward, Takamatsu City, Nara City, Miyakonojo City, Setagaya Ward
(digit glyphs), Morioka City, Tsukuba City, Higashihiroshima City,
Itami City, Kashiwara City, and Yubari City. Amounts and hierarchy
are fixed by to-the-yen agreement with the printed totals, but
low-frequency names may contain similar-glyph substitutions or
truncation as printed. The same applies, with no effect on
amounts, to long-name degradation in Sanda City and Kasuga City,
long-name truncation and misattached name fragments in Hashimoto
City, printed hierarchy-name truncation in Tottori City,
unconnected name fragments in Akashi City, Kawagoe City, Chofu
City (16 fragments) and Takarazuka City (7 fragments), and Oshu
City's embedded OCR text layer (amounts verified to the yen, names
spot-checked). Per-body notes are in `../SOURCES.md`.

Provenance caveats: Toyohashi City's book was obtained as a cache
copy of the official URL and Kesennuma City's as a Wayback Machine
archive copy of the official URL (both official hosts presented a
bot wall); cover, contents and totals were cross-checked, but byte
identity with the official host is unverified. For Suita City,
Miyakonojo City, Ebetsu City, Nagahama City, Kakogawa City and Ota
City (Gunma) the detail-book PDF is on the official domain but the
linking page was not pinned down. Koshigaya City was confirmed
from the Excel edition; re-verification of the PDF source URL and
byte identity is outstanding.

Basis caveats: Mitaka City publishes settled amounts only, so it
is on a collected/spent basis (budget, write-off, outstanding,
carryover and unused are absent from the source and null;
`assessed_yen` equals `collected_yen`). Moriguchi City has 70.87%
revenue section coverage because the source itself prints no
section rows for 28 revenue items (local transfer taxes, grants,
local allocation tax, carryover, etc.); no sections were
synthesised.

Printed-source mismatches are recorded with both values in the
validation documents (`printed_mismatches`), never force-corrected:
Sendai City (¥27,321 in the tobacco-tax assessed amount), Shinagawa
Ward (¥340 between the detail book and the summary table), Ichikawa
City (outstanding-amount offsets of ¥589,000 and ¥465,910, the
refund-pending presentation convention), and Ota City, Gunma (¥120
and ¥33,000 between printed moku values and setsu sums in
budget/unused columns; spent amounts agree to the yen), and Fukaya
City (¥246,500 between the printed revenue grand-total row and the
kan sum in assessed and outstanding amounts; collected and spent
totals agree).

Bodies added 2026-12-23 (20): Himeji, Tachikawa, Kiryu, Kamakura,
Arakawa, Koto, Akita, Fukaya, Niigata, Edogawa, Shibuya, Nagasaki,
Uji, Kasukabe, Ikeda, Settsu, Sakura, Kariya, Ichinoseki and
Hamamatsu — detail books that are image-only or outline-glyph-only,
transcribed by glyph-outline decoding or OCR with crop-level visual
verification of digit corrections. Amounts and hierarchy agree with
the printed totals to the yen (Fukaya's printed-source mismatch
above excepted). Item/section names in most carry
`name_ocr_unverified` / `name_glyph_unverified` flags in
`parse_problems` (names only; per-body counts in `../SOURCES.md`);
Sakura and Kariya had every name glyph transcribed visually and
carry no name flags. Ichinoseki records 28 refund-pending
row-identity differences as `identity_diffs`, and its source URL is
the city's archive listing page, not a direct PDF link; Sakura's
source URL is not recorded in the body JSON (evidence page noted in
`../SOURCES.md`); Kasukabe's source URL is a listing page. The
converter was minimally fixed for these bodies: per-side
`parse_problems_summary` shapes are totalled (prose summaries
recorded as not machine-readable), and field paths escape `.`/`[`
inside keys (substitution-table keys such as `.->監`).

Bodies added 2026-12-30 (16): Ome, Iwata, Kawaguchi, Toyota,
Isahaya, Joetsu, Nishinomiya, Aizuwakamatsu and Kobe (the former OCR
pool: image-only or outline-glyph-only detail books), plus Kurashiki,
Otsu, Yamato, Fujimino, Kama, Ichinomiya and Higashiosaka, whose
"not published online" (Yamato: "unavailable") classifications were
overturned by a recheck on 2026-12-30 that located their detail
books. Six of the seven were extracted from detail books with a text
layer at 100.0% setsu coverage on both sides. Higashiosaka's detail
pages embed text as vector glyph outlines with no text layer; it was
transcribed by glyph-path extraction with raster matching — amounts
match the printed totals to the yen, but names come from glyph
reading with audit corrections and do not carry the same guarantee.
Kobe has no single online detail book; it is assembled from the 18
bureau excerpts of the settlement special committee plus the bill
totals, with moku entries kept as bureau shares, and its revenue
setsu coverage is 79.7347% because 24 revenue moku print no setsu
rows (none were synthesised). Provenance caveats: Kurashiki was
obtained as a viewer-generated PDF whose byte identity with the
posted original is unverified; Kama and Otsu were found via a search
index with the linking page unidentified; Yamato's file survived at
a year-substituted URL. The source URLs of Ome, Kawaguchi, Toyota,
Isahaya, Joetsu, Nishinomiya and Aizuwakamatsu are not recorded in
the body JSON and are marked as unrecorded in `../SOURCES.md`.

Retroactive audit and corrections (2026-12-30): the 193 previously
published bodies were re-audited. No new Kobe-type omissions (missing
setsu with amounts) were found. Systematic extraction errors in
non-main fields (unused, outstanding, carryover, etc.) and
unrecorded refunds/carryovers were found; corrections confirmed
against the source books were applied (non-main-field moku-level
mismatches 714 → 15; identity failures 3,018 → 83). Items not
confirmed against the source are left as they are, with counts
recorded, rather than filled by estimation; the 1,272 empty
expenditure setsu names are likewise not filled with names inferred
from their numbers. Some corrections were made by identity
substitution — values verified by rollup agreement, not read
directly from the printed page. Main-field values (assessed /
spent) are unchanged.

Detail: `FY2024/index/FY2024-layer2-result.json`,
`FY2024-layer2-stage3.json`; narrative log in CONVERSION_LOG.md.
Routine: `src/parquet/layer2_parquet_convert.py`,
`src/parquet/parquet_common.py`, `src/parquet/layer12_parquet_stage3.py`.
