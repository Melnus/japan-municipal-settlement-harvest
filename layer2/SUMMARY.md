# Layer 2 Parquet — verification summary (2026-12-23)

Conversion of the Layer 2 settlement-book JSON (layer2/, FY2024,
193 bodies × data + validation documents) to Parquet. Source JSON is
the canonical copy and was not modified. This replaces the 173-body
set published on 2026-12-16 (see CHANGELOG.md); the previously
published 173 bodies are value-identical in the new Parquet (bodies,
nodes, cells and validation-bodies rows compared row by row).

All 301 design targets (277 bodies with population ≥100,000 plus 24
with anomalous fiscal indicators) have now been attempted
(2026-12-23): 193 confirmed and published here, 9 with detail books
online but image/outline-only (needs OCR, about 2.96% of national
FY2024 expenditure), 94 whose detail books exist but are not
published online, and 5 unavailable. Bodies not confirmed are not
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

- Bodies 193 (about 40.59% of national FY2024 expenditure, Layer 1
  ordinary-account basis; independently recomputed from Layer 1
  totals: 28,054,223,248 / 69,109,223,128 thousand yen); nodes
  315,975 (expenditure: kan 2,455 / kou 6,873 / moku 24,124 / setsu
  197,597; revenue: kan 4,321 / kou 8,150 / moku 22,183 / setsu
  50,272); cells 203,252.
- Size: JSON 76,842,078 bytes → Parquet 7,146,477 bytes (9.3%).
  5 Parquet files.
- Stage 1 cross-checks against the validation documents: node
  counts per level/side match for all 193 bodies; expenditure moku
  spent sums equal the validation parsed sums for all 193;
  parse_problems totals match parse_problems_summary where that
  summary is present in machine-readable form (30 of 193 bodies;
  Edogawa's summary is prose and recorded as not machine-readable,
  the field is absent in the other 162 and recorded as such;
  parse_problems is a per-side dict in 132 bodies, a plain list in
  58, and absent in 3 — Higashihiroshima, Obihiro and Tottori, which
  also carry no printed_totals — all recorded as shapes); validation
  results: pass × 193.
- Stage 2: all 386 documents reconstructed from Parquet and
  strictly deep-compared (types included): 2,379,860 cells compared,
  mismatches 0.
- Stage 3: Layer 2 codes ↔ Layer 1 FY2024 codes: 193 / 193 matched.

## Revenue cross-check (corrected 2026-12-16)

Until 2026-12-16 this summary reported that for 111 of the 114
bodies the JSON tree's revenue moku collected_yen sum differed
from the validation document's parsed_sum_yen. That was a
comparison error in the converter, not a data defect: the
validation parsed_sum is on the assessed_yen （調定額） basis, and
the check wrongly compared collected_yen （収入済額） against it.

Corrected check (moku assessed_yen sum vs validation
parsed_sum_yen): 173 of 193 bodies match exactly. The 20
exceptions (Shizuoka City, Sagamihara City, and 18 of the 20 bodies
added 2026-12-23) have validation parsed_sum on the collected_yen
basis instead and equal their moku collected_yen sum; the earlier
two are Shizuoka City and Sagamihara City, whose
validation parsed_sum is on the collected_yen basis instead and
equals their moku collected_yen sum (Shizuoka: assessed
388,673,295,816 / collected = validation 387,089,852,388;
Sagamihara: assessed 366,524,856,885 / collected = validation
359,794,590,156). Both sums are recorded per body in the stage-1
result (`crosschecks`); neither is corrected. Mitaka City is
collected-basis by source design (see below), so its assessed and
collected sums coincide. Akashi City prints no revenue grand
total (only the collected amount, ¥131,291,999,787); its assessed
moku sum is ¥135,906,794,419 and the printed-total comparison is
recorded as not applicable.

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

Detail: `FY2024/index/FY2024-layer2-result.json`,
`FY2024-layer2-stage3.json`; narrative log in CONVERSION_LOG.md.
Routine: `src/parquet/layer2_parquet_convert.py`,
`src/parquet/parquet_common.py`, `src/parquet/layer12_parquet_stage3.py`.
