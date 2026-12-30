# japan-municipal-settlement-harvest

A database of settlement (final accounts) data for every municipality in Japan, collected and verified in machine-readable form.

What was your city's tax money spent on, and is that more or less than the next city over? This database exists to answer questions like that. Settlement books differ in format from municipality to municipality, and many are published only on paper or as image PDFs, so we collect them nationwide and put them in a form that can be compared. It serves everyone from school research projects to local public finance research, municipal comparison, and checking how tax money is used.

Municipal settlements are published at inconsistent levels of detail and in inconsistent formats from one municipality to another, and are repeatedly transcribed and aggregated on their way into national and prefectural statistics. This project collects the published material directly from the edge, and builds a database while verifying it against the arithmetic of the settlement documents themselves (totals = the sum of their breakdowns).

For SQL access, the Hugging Face mirror ([Melnus/japan-municipal-settlement-harvest](https://huggingface.co/datasets/Melnus/japan-municipal-settlement-harvest)) is convenient. A snapshot is also deposited on Zenodo (version DOI: [10.5281/zenodo.25269648](https://doi.org/10.5281/zenodo.25269648); all-versions DOI: [10.5281/zenodo.25078420](https://doi.org/10.5281/zenodo.25078420); the deposit is the 2026-12-16 snapshot from when Layer 2 stood at 173 bodies; a 209-body version has not yet been deposited).

Current figures: [STATUS.md](STATUS.md). Contributing (pull requests welcome): [CONTRIBUTING.md](CONTRIBUTING.md). Summary for AI crawlers: [llms.txt](llms.txt). Funding and conflicts of interest: [FUNDING.md](FUNDING.md). Corrections and additions: [CHANGELOG.md](CHANGELOG.md). Project white paper: [docs/WHITEPAPER.md](docs/WHITEPAPER.md). Method documents: [docs/README.md](docs/README.md).

## Contents

### Layer 1: Fiscal Status Compendia / Settlement Cards (`layer1/`)

- FY2020–FY2024 × all 1,741 municipalities = **8,705 records**
- Total revenue and expenditure, breakdowns by purpose and by nature of expenditure, real balance, financial capability index, current account ratio, real debt service ratio, future burden ratio, population, households, and area
- Verification: arithmetic checks (sum of the purpose breakdown = total expenditure; sum of the nature breakdown = total expenditure, etc.) were run on every record — **8,699 records pass all checks / 2 fail (Iga City, FY2023 and FY2024) / 4 unverified (the revenue check only could not be performed)**
- Items with no source are recorded as null and are never filled in by conjecture
- Storage format is Parquet (per fiscal year: a long format of bodies / columns / cells, plus indexes). Converted from the source JSON (235 files by prefecture × fiscal year, 19,216,124 bytes) to 15 Parquet files totalling 2,217,828 bytes. The conversion used the same three-stage verification as Layer 1.5 — before conversion, after conversion, and at join time — with zero mismatches across all values, and each record's verification state (pass / fail / unverified) preserved as-is. The source JSON is retained as the canonical copy; the JSON version also remains available in the Git history

The Parquet files require no special tooling. With DuckDB, for example:

```sql
-- Layer 1, FY2024: total expenditure of Kashiwa City (122173), in thousand yen
SELECT field_path, value_int
FROM read_parquet('layer1/FY2024/FY2024-layer1-cells.parquet')
WHERE municipality_code = '122173' AND field_path = 'total_expenditure_thousand_yen';
```

### Layer 1.5: Individual Data of the Local Public Finance Situation Survey (`layer15/`)

- Survey-table data from e-Stat (government statistics code 00200251). All fiscal years FY2020–FY2025 have been ingested
- Two parts: the main set (priority tables: revenue and expenditure breakdowns, local taxes, allocation tax, funds and local bonds, and the purpose × nature cross tables) and the extension (all remaining tables)
- The unit is the body code; all 1,741 municipalities are present for every fiscal year (the total number of bodies, including partial-affairs associations and wide-area unions, is 3,053–3,108 depending on the year)
- Storage format is Parquet (a long format of bodies / columns / cells per body), with sources and SHA256 recorded per body in an index. A three-stage verification — before conversion, after conversion, and at join time — was performed; the all-cell comparison found zero mismatches
- In the cross-check against the main set, 18 mismatches were found in 62,676 comparisons; none were corrected, and both values are recorded (layer15_ext_deviation_candidates). The five FY2025 tables whose formats changed (33, 40, 41, 42, 93) were initially left unparsed; they were parsed against the survey-2026 forms and integrated on 2026-12-10 (see `CHANGELOG.md`)

Reading the Parquet files requires no special tooling. With DuckDB, for example:

```sql
-- One municipality's rows from the FY2024 main set
-- (cells columns: municipality_code, table_no, row_name, column_key, value)
SELECT table_no, row_name, column_key, value
FROM read_parquet('layer15/FY2024/FY2024-layer15-cells.parquet')
WHERE municipality_code = '122173'  -- Kashiwa City, Chiba
LIMIT 10;
```

### Layer 2: Settlement Books (kan / kō / moku / setsu level) (`layer2/`)

The four levels of the municipal account classification, from the broadest category down to the line item: *kan* （款， top-level category) → *kō* （項， sub-category) → *moku* （目， item) → *setsu* （節， line item, by nature of expenditure).

- Parsed itemised statements (jiko-betsu meisai-sho) from the settlement books published by each municipality
- For FY2024, contains the **209 bodies (as of 2026-12-30)** for which the rollup from setsu → moku → kō → kan matched the printed totals of the settlement book to the yen (about 44.87% of national expenditure as of 2026-12-30; all 301 target bodies — 277 with population ≥100,000 plus 24 with anomalous fiscal indicators — have been attempted: 209 confirmed / 88 with detail books not published online / 4 unavailable. The nine bodies that previously needed OCR are now all confirmed, and the OCR pool is empty. The 301 targets are a selected layer of the 1,741 municipalities; the 209 bodies are not the national detail. This README carries the current confirmed count)
- Data for bodies that did not pass the arithmetic check is not included
- Note: Inazawa City, Koganei City, Sapporo City, Sakai City, Itabashi Ward, Takamatsu City, Nara City, Miyakonojo City, Setagaya Ward, Morioka City, Tsukuba City, Higashihiroshima City, Itami City, Kashiwara City and Yubari City had their item/line names recovered from the glyph layer of their settlement-book PDFs (CID glyph map or substitution-cipher text layer). Amounts and hierarchy are fixed by to-the-yen agreement with the printed totals, but low-frequency names may contain similar-glyph substitutions or truncation as printed (likewise, with no effect on amounts: long-name degradation in Sanda City and Kasuga City, long-name truncation and misattached name fragments in Hashimoto City, printed hierarchy-name truncation in Tottori City, unconnected name fragments in Akashi City, Kawagoe City, Chofu City and Takarazuka City, and the embedded OCR text layer in Oshu City; per-body notes are in `SOURCES.md`)
- Note (20 bodies added 2026-12-23): Himeji, Tachikawa, Kiryu, Kamakura, Arakawa, Koto, Akita, Fukaya, Niigata, Edogawa, Shibuya, Nagasaki, Uji, Kasukabe, Ikeda, Settsu, Sakura, Kariya, Ichinoseki and Hamamatsu had detail books that are image-only or outline-glyph-only. They were transcribed by glyph-outline decoding or by OCR with crop-level visual verification of digit corrections; amounts and hierarchy are fixed by to-the-yen agreement with the printed totals. Some item/section names carry `name_ocr_unverified` / `name_glyph_unverified` flags (per-body counts in `parse_problems` and `SOURCES.md`); names only, amounts unaffected. Sakura and Kariya had every name glyph transcribed visually, so they carry no name flags (Sakura keeps 8 printed non-standard section names as printed). Fukaya's printed revenue grand-total row exceeds the kan sum by ¥246,500 in both assessed and outstanding amounts; both values are recorded in `printed_mismatches` (collected and spent totals agree). Ichinoseki records 28 row-identity differences from refund-pending amounts printed in the remarks as `identity_diffs`, and its source URL is the city's archive listing page, not a direct PDF link. Sakura's source URL is not recorded in the body JSON; the evidence page is noted in `SOURCES.md`. Kasukabe's source URL is likewise a listing page
- Note (16 bodies added 2026-12-30): Ome, Iwata, Kawaguchi, Toyota, Isahaya, Joetsu, Nishinomiya, Aizuwakamatsu and Kobe are the former OCR pool (image-only or outline-glyph-only detail books). Kobe publishes no single online detail book; it is assembled from the 18 bureau excerpts of the settlement special committee plus the bill totals, with moku entries kept as bureau shares, and its revenue setsu coverage is 79.7347% because 24 revenue moku print no setsu rows (none were synthesised). Kurashiki, Otsu, Yamato, Fujimino, Kama, Ichinomiya and Higashiosaka had previously been classified as "detail book not published online" (Yamato as "unavailable"); a recheck on 2026-12-30 located their detail books and overturned those classifications. Six of the seven were extracted from detail books with a text layer, at 100.0% setsu coverage on both sides matching the printed totals to the yen. Higashiosaka's detail pages embed text as vector glyph outlines with no text layer; it was transcribed by glyph-path extraction with raster matching. Its amounts match the printed totals to the yen, but its names come from glyph reading with audit corrections and do not carry the same guarantee as the amounts. Kurashiki was obtained as a viewer-generated PDF whose byte identity with the posted original is unverified; Kama and Otsu were found via a search index with the linking page unidentified; Yamato's file survived at a year-substituted URL. The source URLs of Ome, Kawaguchi, Toyota, Isahaya, Joetsu, Nishinomiya and Aizuwakamatsu are not recorded in the body JSON (provenance in `SOURCES.md`)
- Note (retroactive audit and corrections, 2026-12-30): the 193 previously published bodies were re-audited; no new Kobe-type omissions (missing setsu with amounts) were found. Systematic extraction errors in non-main fields (unused, outstanding, carryover, etc.) and unrecorded refunds/carryovers were found. Corrections confirmed against the source books were applied (non-main-field moku-level mismatches 714 → 15; identity failures 3,018 → 83). Items not confirmed against the source are left as they are, with counts recorded, rather than filled by estimation. The 1,272 empty expenditure setsu names are likewise not filled with names inferred from their numbers; printed names are transcribed as-is, and what is absent stays absent. Revenue grand totals remain on mixed bases — assessed basis for 171 bodies, collected basis for 38 — with the basis annotated per body rather than unified. Main-field values (assessed / spent) are unchanged by these corrections. Some corrections were made by identity substitution — values verified by rollup agreement, not read directly from the printed page
- Note: Toyohashi City's book was obtained as a cache copy of the official URL and Kesennuma City's as a Wayback Machine archive copy of the official URL (both official hosts presented a bot wall; cover, contents and totals cross-checked, byte identity with the official host unverified). For Suita City, Miyakonojo City, Ebetsu City, Nagahama City, Kakogawa City and Ota City (Gunma) the detail-book PDF is on the official domain but the linking page was not pinned down. Koshigaya City was confirmed from the Excel edition; re-verification of the PDF source URL and byte identity is outstanding
- Note: mismatches inside the printed source are not force-corrected; both values are recorded in the validation documents (`printed_mismatches`): Sendai City ¥27,321, Shinagawa Ward ¥340, Ichikawa City offsets of ¥589,000 and ¥465,910, Ota City (Gunma) ¥120 and ¥33,000 in budget/unused columns, Fukaya City ¥246,500
- Note: Mitaka City is on a collected/spent-only basis (budget, write-off, outstanding, carryover and unused are absent from the source and null; `assessed_yen` equals `collected_yen`). Moriguchi City has 70.87% revenue section coverage because the source itself prints no section rows for 28 revenue items (no sections were synthesised). Akashi City prints no revenue grand total, only the collected amount. Takarazuka City prints pages as "volume:page" strings, so the nodes `page` column is null and the original values are preserved in cells under `node_extra`
- Storage format is Parquet (under `FY2024/`: bodies / nodes / cells / validation-bodies / columns, plus indexes). Converted from the source JSON (84,861,500 bytes) to 5 Parquet files totalling 7,846,405 bytes, under the same three-stage verification as Layer 1, with zero mismatches across all 418 documents and 2,625,752 compared cells. The source JSON is retained as the canonical copy; the JSON version also remains available in the Git history

## Known exceptions

- Iga City, FY2023 and FY2024: there is a ¥1,000 discrepancy between the sum of the nature-of-expenditure breakdown and total expenditure. Because the discrepancy is on the supply side (in the published material itself), both values are recorded without correction and the records are kept as exceptions
- Other discrepancies are recorded, together with the reasons for each determination, in registry/deviation_candidates.json (the deviation-candidate ledger)

## Repository layout

- `layer1/` … Layer 1 Parquet (by fiscal year; bodies / columns / cells plus indexes)
- `layer15/` … Layer 1.5 Parquet (by fiscal year; bodies / columns / cells plus indexes)
- `layer2/` … Layer 2 Parquet (by fiscal year; bodies / nodes / cells plus indexes)
- `docs/` … Policy, collection and verification methods, surveys, and Layer 2 batch reports. The project white paper is `docs/WHITEPAPER.md`
- `registry/` … The manifest, index, exception ledger, deviation-candidate ledger, and Layer 2 target lists and inventories
- `src/` … The full set of scripts used for collection, parsing, and verification
- `CHANGELOG.md` … Corrections and additions to the published data, with ranges and reasons

## Data sources

- Ministry of Internal Affairs and Communications (MIC), "Municipal Settlement Cards" and "Fiscal Status Compendia", and material published by prefectures and municipalities
- e-Stat, "Individual Data of the Local Public Finance Situation Survey" (Layer 1.5)
- Per-layer sources and, for Layer 2's 209 bodies (published 2026-12-30), each body's source document name, source URL(s), and extraction method are listed in [SOURCES.md](SOURCES.md)

The original published documents (PDF / Excel) are not included in this repository. The collected data is stored in this repository as-is. All layers are stored in Parquet format (Layer 1 under `layer1/`, Layer 1.5 under `layer15/`, Layer 2 under `layer2/`); the earlier JSON versions remain in the Git history.

## Related tool

**office2parquet**, a library for moving between office spreadsheets and Parquet, is published in a separate repository. It can open this dataset's Parquet files on the spreadsheet side, and write a spreadsheet table out to Parquet with pinned column types (a Google Sheets add-on version, and `@melnus/office2parquet` on npm). The conversion in this repository is done by the scripts in `src/`; the library is the spreadsheet-side counterpart.

- https://github.com/Melnus/parquet-library
- https://www.npmjs.com/package/@melnus/office2parquet

## Licence

- The collected data is provided under **CC BY 4.0** (Attribution). You may use the data provided you credit this repository (japan-municipal-settlement-harvest) as the source. See `DATA_LICENSE.md` for details
- Program code (including `src/`) is under **MIT** (the repository's `LICENSE`)

## Author

Melnus

---

*English translation of the Japanese README (`README.md`). Where the two differ, the Japanese README is authoritative. Corrections and additions to the published data are recorded in `CHANGELOG.md`.*
