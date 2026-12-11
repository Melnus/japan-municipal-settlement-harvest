# From the Edge Inward: A Verified, Machine-Readable Database of Japanese Municipal Settlements

**White paper / project report, 2026-12-11**
Project: japan-municipal-settlement-harvest (the "Harvester")
Author: Melnus
Status: Published 2026-12-11. Figures are taken from the project's own records (manifest, ledgers, and layer reports) as cited in §8.

---

## Abstract

Japan's 1,741 municipalities each publish their annual settlements (final accounts), but the publications differ in granularity, format, and location, and the figures pass through repeated transcription and aggregation — municipality to prefecture to the Ministry of Internal Affairs and Communications (MIC) — before they appear in national statistics. The published compendia can lag the underlying settlements by roughly two years.

The Harvester collects the published material directly from the edge and builds a database whose values are fixed by the arithmetic of the settlement documents themselves, not by generation or estimation.

A concrete example of what this yields: Kashiwa City's settlement book contains 1,115 expenditure line items (setsu). Parsed and rolled up through the book's own classification, they reproduce the printed expenditure total of ¥168,389,488,303 exactly, to the yen (§4.3). Because every yen is placed in the classification, the city's delegation-expenditure rows can then be enumerated completely — all 101 of them — which is the starting point of the contractor-layer pilot (§4.4).

It currently comprises: Layer 1, settlement-card data for all 1,741 municipalities over FY2020–FY2024 (8,705 records, all arithmetically verified, with failures and unverifiable items recorded rather than repaired); Layer 1.5, the full survey-table data of the MIC's Local Public Finance Situation Survey obtained from e-Stat, including purpose × nature cross tables, for FY2020–FY2025, stored in Parquet after a three-stage verification; Layer 2, section-level (setsu) data parsed from municipal settlement books, admitted only for bodies whose internal rollups reproduce the printed totals to the yen (114 bodies for FY2024 as of 2026-12-11, about 29.82% of national expenditure); and a contractor layer, at pilot stage, that links delegation expenditure to the corporations that received it, keyed by corporate number.

This paper describes the problem, the architecture, the method, the measured results, and — in equal detail — the limits and unresolved items.

Figures in this paper are as of their stated dates; for the current state see `STATUS.md` in the repository root.

## 1. Problem setting

### 1.1 Policy effects materialise at the municipal level

National and prefectural fiscal figures are aggregations of municipal ones. If the goal is to evaluate what public money does, the smallest unit at which expenditure is actually decided and executed is the municipality. The Harvester therefore treats the municipality as the atomic unit: prefectural and national figures are derived aggregations, and aggregation runs one way only — upward from the edge, never disaggregated downward.

### 1.2 The publication relay and its lag

The standard route for municipal fiscal data is a relay: each municipality compiles its settlement; prefectures transcribe and aggregate; the MIC transcribes and aggregates again into the Fiscal Status Compendia (zaisei jōkyō shiryōshū) and settlement cards. The relay is slow — the compendia lag the settlements by about two years — and, from outside, its intermediate steps cannot be inspected: a user of the national statistics has no way to re-perform the transcription. The Harvester's purpose is therefore not to correct the relay but to make the figures verifiable. Collecting from the edge makes that possible: the settlement document itself carries the arithmetic (every breakdown must sum to its total), so a collector at the edge can check internal consistency without waiting for the relay.

The measurement, once made, revised the project's own assumption. When all 8,705 Layer 1 records were re-extracted from the MIC settlement-card workbooks and compared field by field, 8,694 agreed on every field and 4 more differed by rounding only (§4.1): the relay proved considerably more accurate than the framing "each transcription is an opportunity for error" would suggest. What edge collection adds is a discrepancy surface — the 7 records / 15 fields where routes disagree are preserved as deviation candidates, and the cases where two published sources contradict each other (§5.1, §5.2) become visible at all. That, rather than error correction, is the measured contribution.

### 1.3 Format dispersion

There is no single publication format. Depending on the prefecture and municipality, the same data appears as Excel workbooks, PDFs (some of them effectively unreadable, e.g. CID fonts not embedded), HTML tables, or entries inside prefectural e-procurement systems. Any nationwide collection is therefore an exercise in handling many publication channels, and in recording — per record — which channel and document a value came from.

### 1.4 What "verified" can and cannot mean here

The verification in this project establishes two things: that values were not corrupted in transcription or parsing, and that the source documents are internally arithmetically consistent. It does not establish that a published value corresponds to reality. Where two official sources disagree, the project records both values and leaves the question of authority open (§5).

## 2. Architecture

The database is organised in layers, each with its own guarantee. Guarantees are never mixed across layers.

| Layer | Content | Unit | Guarantee |
|---|---|---|---|
| Layer 1 | Fiscal Status Compendia / MIC settlement cards | Municipality × fiscal year | Transcription from published material + full arithmetic verification |
| Layer 1.5 | Individual data of the Local Public Finance Situation Survey (e-Stat, statistics code 00200251), all survey tables | Body code (municipalities and joint bodies) | Mutual cross-checking between two extractions of the same survey; **not** independent verification |
| Layer 2 | Itemised statements from municipal settlement books (general account), kan / kō / moku / setsu level | Municipality | Admitted only where setsu → moku → kō → kan rollups match the printed totals to the yen, for both revenue and expenditure |
| Contractor layer | Recipients of delegation expenditure, linked to Layer 2 rows | Contract / case | The link between a verified expenditure row and an external public record; the strength of each link is stated per record |

Terminology used below. Japanese municipal accounts classify expenditure in four nested levels:

| Term | Meaning |
|---|---|
| *kan* （款） | Top-level category — the broad function (e.g. welfare, education, public works) |
| *kō* （項） | Sub-category within a *kan* |
| *moku* （目） | Item within a *kō* |
| *setsu* （節） | Line item — the finest level, classified by the nature of the expenditure |
| *itakuryō* （委託料） | Delegation / outsourcing expenditure (a *setsu*) |
| *hōjin bangō* （法人番号） | The 13-digit corporate number assigned to corporations in Japan |

### 2.1 Layer 1

Settlement-card level data: total revenue and expenditure, breakdowns by purpose and by nature, real balance, and the principal fiscal indicators (financial capability index, current account ratio, real debt service ratio, future burden ratio), plus population, households, and area. FY2020–FY2024 × 1,741 municipalities = 8,705 records. The data was collected as JSON by prefecture and year (235 files, 19,216,124 bytes); since 2026-12-10 the layer is stored and published in Apache Parquet (per fiscal year: bodies / columns / cells; 15 files, 2,217,828 bytes), converted under a three-stage verification of the same design as Layer 1.5 — pre-conversion census, full post-conversion comparison (454,236 leaf values, zero mismatches, per-record SHA256 reproduced), and join checks against Layer 1.5 (1,741 / 1,741 municipalities in every year). Each record's verification state (pass / fail / unverified) is preserved in the conversion. The source JSON is retained as the canonical copy.

### 2.2 Layer 1.5

The survey tables underlying the settlement cards, obtained as individual data from e-Stat. The main set covers the priority tables (02, 04, 05, 07–13, 14, 20), whose core is the purpose × nature cross tables (tables 07–13) — the post-reclassification values that cannot be reconstructed from Layer 2 section data (§3.4). The extension set covers all remaining parseable tables (62 tables for FY2020–FY2024; FY2025 initially 57, with five format-changed tables integrated on 2026-12-10 to reach 62, §5.3). Bodies include wide-area unions and partial-affairs associations in addition to the 1,741 municipalities, which are complete for every year. Since 2026-12-10 the layer is stored and published in Apache Parquet (§4.2).

### 2.3 Layer 2

Section-level data parsed from the settlement books (kessansho) that municipalities themselves publish. This is the most expensive layer per body — a settlement book runs to hundreds of pages — so coverage is prioritised by scale (§3.3) and gated by arithmetic (§3.2). The data was collected as JSON; since 2026-12-10 the layer is stored and published in Apache Parquet (bodies / nodes / cells / validation-bodies / columns), converted under the same three-stage verification design. At conversion time the layer held 14 bodies (5 files, 579,609 bytes; full post-conversion comparison of 181,003 leaf values, zero mismatches; joins against Layer 1 FY2024 matched 14 / 14). As of 2026-12-11 it holds 114 bodies (Parquet 3,903,568 bytes; 1,372,566 cells compared, zero mismatches; joins 114 / 114). The source JSON is retained as the canonical copy. With this conversion, all published layers of the Harvester share one storage format.

### 2.4 Contractor layer (pilot)

Layers 1–2 answer "how much was spent, on what". The contractor layer asks "who received it". Because corporate names do not appear in settlement books, the roster is built from external public records — bid results, contract disclosures, designated-manager disclosures — and linked to Layer 2 delegation-expenditure rows by the key *municipality code + fiscal year + kan / kō / moku / setsu*. Recipients are keyed by corporate number (hōjin bangō, 13 digits), confirmed against the National Tax Agency's public systems. The purpose is audit, not credit rating: flags mark points an auditor should look at; a flag is not a finding of wrongdoing. The layer is at pilot stage and is **not published** (§4.4, §5.5).

## 3. Method

### 3.1 Tiered search routine

Sources are searched by descending granularity — national statistics, then prefectural statistics, then municipal sites — and, within the municipal tier, by document type in the order: report → overview → compendium / settlement card → settlement book / financial statements. Links are inventoried before files are fetched. A municipality for which no report or overview exists at any tier is treated as lacking the capacity to produce usable data; any value derived for it belongs in a separate, flagged derived layer, never in the measured data.

Collection etiquette is fixed: at most about one request per second per host, a single connection, at most two retries. All source files are retained, and every record carries its provenance (document type, tier, source).

### 3.2 Arithmetic gates

Numbers are fixed by arithmetic validation, not generated.

- **Layer 1**: for every record, sum of the purpose breakdown = total expenditure; sum of the nature breakdown = total expenditure; where the revenue breakdown is available, its sum = total revenue; record counts per prefecture × year = the number of municipalities; presence of mandatory fields.
- **Layer 2**: a body is admitted only if the setsu → moku → kō → kan rollups reproduce the settlement book's printed totals to the yen, on both the revenue and expenditure sides. Bodies that fail are not published; the reason is classified and entered in a ledger.

### 3.3 Prioritisation by scale

Layer 2 effort is allocated by measured scale. In FY2024, the 277 bodies with population ≥ 100,000 are 16% of all municipalities but account for 65.5% of expenditure; the 543 bodies under 10,000 account for 4.8%. Bodies not attempted in detail are recorded as "out of scope by scale criterion" — a different state from "missing", and the two are never conflated.

### 3.4 Separation rules

- **No fitting.** Values are never adjusted to make totals agree. Where sources disagree, both values are recorded.
- **Nulls stay null.** A field absent from a source remains null. Supplementation from a second source is allowed only after a definition check, and the supplement's source is recorded on the record (e.g. households, §4.1).
- **Estimates are separable.** Derived or estimated values are flagged and stored so they can be mechanically separated from measured values. In the contractor layer, everything downstream of a prime contractor (subcontracting, onward distribution inside a cooperative or a medical association) is estimate territory and is marked as such.
- **Account bases are not mixed.** Layer 1/1.5 are on the ordinary-account (futsū kaikei) basis; Layer 2 is on the general-account (ippan kaikei) basis. Their totals legitimately differ and equality is never claimed. Likewise, nature-of-expenditure values reconstructed from Layer 2 sections cannot reproduce the reclassifications performed in the settlement statistics (notably welfare assistance vs. subsidies), so reconstructed values are kept separate from Layer 1 values.

### 3.5 Ledgers

Exceptions and deviation candidates are first-class outputs, kept in registries alongside the data: the exception ledger (records that fail or cannot be verified, with reasons), the deviation-candidate ledger (values that disagree across routes, both values preserved), and per-layer inventories. A missing public record is treated as an observation limit, not as zero, concealment, or evidence of a problem.

## 4. Results

### 4.1 Layer 1: complete, with a published failure list

All 8,705 records (FY2020–FY2024 × 1,741 municipalities) were collected. Final verification state:

- **8,699 records pass all checks.**
- **2 records fail**: Iga City, FY2023 and FY2024 — in each, the supply-side figures disagree by ¥1,000. No tolerance was introduced and the values were not corrected (§5.1).
- **4 records are unverified for the revenue check only** (Asago FY2021, Nago FY2023, Itoshima FY2024, Sarufutsu FY2024): the revenue breakdown could not be extracted by the PDF route; all other checks pass.

Cross-route corroboration performed along the way:

- A full re-extraction of all 8,705 records from the MIC settlement-card workbooks agreed on every field for 8,694 records; 4 differed by rounding only; 7 records / 15 fields were registered as deviation candidates without overwriting.
- Households: the Layer 1 field was verified to equal the 2020 census count of *total* households (as opposed to general households), and 142 card-sourced records were supplemented on that basis, with provenance recorded.
- Future burden ratio: all 8,705 records were checked against the MIC's official soundness-ratio tables. All 4,351 numeric values matched; all 4,318 nulls correspond to "−" (no future burden / not calculated) in the official table. The field was therefore correctly left null in those records rather than filled.

### 4.2 Layer 1.5: full ingestion and Parquet conversion with three-stage verification

- Inventory: 131 datasets per survey year × 5 years = 655 catalogued for FY2020–FY2024 (75 real tables); originals retained (approx. 2.4 GB). FY2025 (survey year 2026, published 2026-11-27) was ingested ahead of Layer 1, which is not yet published for FY2025.
- Cross-check against Layer 1 (main set): 261,150 comparisons — 261,149 matching, 1 deviation candidate, **zero value-conflict mismatches**. The single candidate was a Layer 1 null (Itoshima FY2024 real balance) against a Layer 1.5 value of ¥1,261,789 thousand. Because both layers derive from the same survey, this is mutual extraction verification, not independent verification.
- Cross-check of the extension set against the main set: 62,676 comparisons, **18 mismatches**, all recorded with both values (the largest cluster is transfers-out, table 27 vs. table 14, 13 cases, mostly ±¥1 thousand with a few larger ones).
- Parquet conversion (2026-12-10): all 12 files (main + extension, FY2020–FY2025) were converted under sorting rules whose unit is the municipality (body code) and in which prefecture is an attribute, not a folder — so that bodies spanning prefectures (partial-affairs associations, wide-area operators) are joined by code rather than split by directory. Source JSON totalled 19,609,232,671 bytes; the Parquet output is 307,474,457 bytes (1.57%), in 36 files, the largest 41,945,292 bytes. (The 307 MB figure is the Parquet files alone. The published `layer15/` directory totals 475,323,666 bytes — about 454 MiB — because it also carries the per-year index JSON files, ≈168 MB, that record each body's provenance and SHA256.) Verification ran in three stages: (1) pre-conversion consistency of the source JSON; (2) post-conversion comparison of **all 395,428,621 cells at conversion time — zero mismatches** (401,055,483 cells as of 2026-12-11 after the integrations and corrections below); (3) joins — Layer 1.5 municipalities join to Layer 1 with zero missing in either direction for every year (FY2025 joined against FY2024 Layer 1, as FY2025 Layer 1 is unpublished). Known carried-over states (the 18 mismatches above) were inherited unmodified. The five initially unparsed FY2025 tables were parsed against the survey-year-2026 format and integrated on 2026-12-10 (§5.3).
- Correction example (table 40): the FY2024 extension table 40 (road-traffic safety measures) was found to be missing its 13th column (the total column of the repair-cost block, 3,062 bodies × 3 rows = 9,186 cells), because the source header row labels only columns 001–012 and the parser ingested labelled columns only; the repair-cost rows also carried the installation-cost block's headings. The table was re-parsed from the originals into two parts, the total identity was verified for every body, and all previously published cells (220,464) were confirmed unchanged. The same flaw was then found and corrected in FY2020–FY2023 on 2026-12-11 (about 3,100 cells per year; 890,496 previously published cells confirmed unchanged). Both corrections are recorded in `CHANGELOG.md` with scope and cause.
- A single-file HTML reader/writer for the Parquet data (offline, with search, filtering, and export to Parquet/JSON/CSV) was built and verified in a real browser; on a phone, the practical unit is a per-municipality × table extract.

Layer 1.5 is published in the repository under `layer15/`.

### 4.3 Layer 2: from 14 pilot bodies to 114 (2026-12-11)

The Kashiwa City pilot (763-page settlement book) established the method: expenditure 116 moku / 1,115 setsu totalling ¥168,389,488,303 at 100% section coverage, with internal rollups matching the printed totals to the yen. Four batches extended this to **14 confirmed bodies, covering 3.2933% of national FY2024 expenditure** (pilot phase). Expansion continued in expenditure order; as of 2026-12-11, **114 bodies are confirmed and published, covering about 29.82% of national FY2024 expenditure** (see `STATUS.md` for the current count). At pilot stage, settlement-book links had been found for 135 of the 277 bodies with population ≥ 100,000 (48.7%). Deep-diving beyond the link inventory — fiscal-year budget/settlement pages and council document routes — repeatedly found books the inventory had recorded as summary-only, which is how coverage reached 114 bodies by 2026-12-11. The remaining constraint is publication practice: a substantial share of large municipalities publish the detail book only on paper, as image-only scans, or not at all (§5.4).

### 4.4 Contractor layer: pilot and first chain pass (unpublished)

- **Kashiwa pilot.** Of Kashiwa's 101 FY2024 delegation-expenditure (itakuryō) rows, the top 10 by amount (¥12,660,480,040, 66.4% of the ¥19,068,136,736 total) were traced: 1 identified, 4 partially identified, 5 unidentified; 6 corporations confirmed to corporate number. The unidentified five are recorded with the reason — the city does not publish a per-project breakdown at moku level, and external records do not connect at row level. That is where observation ends, and it is recorded as such.
- **Identity discipline.** A corporate number is assigned only when name and head-office address both match in the National Tax Agency's public systems. Same-name different companies are split; where they cannot be split, no number is assigned. Where the counterparty of record is an intermediary body (for example a cooperative or an industry association), the edge runs to that body — its corporate number is recorded — and any onward distribution to its members is estimate territory.
- **National linkage check.** In the GEPS-family public-procurement master (206,886 records, FY2020–2026, keyed by corporate number), all six pilot corporations return zero hits, with a control scan confirming the search works. This does not mean "no national work": a contract notice published by a national-tier institution documents work by one of the six that the GEPS family does not contain. On current evidence the six are municipal-local in character.
- **Chain pass 1 (nation → Chiba Prefecture → Kashiwa).** 12 national-tier edges, 8 prefectural edges (12 recipients, 8 corporate numbers verified), and funding-source composition connected to all 10 Kashiwa pilot rows at kō level. Two points are structural: the prefecture's goods/delegation award results exist only inside the Chiba e-procurement system and are not machine-fetchable; and the apportionment from kō to individual rows does not exist in published material, so row-level amounts are recorded as *not separable* rather than estimated silently. The clearest prefecture → city flow is tax-collection costs (prefectural expenditure ¥768,891 thousand = 43.8% of the kō total). For waste/cleaning, the corresponding figures are national funds of ¥3,128 thousand (0.04%) and prefectural funds of zero: at kō level, almost none of that function's funding reaches the city through the national or prefectural tiers.

## 5. Honest limits and unresolved items

### 5.1 The Iga ¥1,000 discrepancies

Iga City FY2023 and FY2024 each fail verification by exactly ¥1,000 on the supply side. Whether a ±¥1,000 tolerance should be allowed is a policy decision that has not been taken; until it is, the records stand as failures, uncorrected.

### 5.2 Tatsuno Town FY2022

The dataset records a future burden ratio of 4.1 (and a real debt service ratio of 7.4) where the official table and the settlement card show "−" (and 6.8). Both are recorded; which is authoritative is undecided.

### 5.3 Five FY2025 tables: initially unparsed, integrated 2026-12-10

In the FY2025 (survey year 2026) extension set, tables 33, 40, 41, 42, and 93 changed format in ways that made inheriting the previous year's semantics unsafe (row-set mismatch, added columns, missing columns, reorganisation). They were initially left unparsed and recorded as such rather than parsed on a guess. On 2026-12-10 they were parsed against the survey-year-2026 format specification (row names taken from the official preparation guidelines, not guessed) and integrated, bringing the FY2025 extension set to 62 tables.

### 5.4 The Layer 2 publication wall

Only 135 of 277 large municipalities publish a settlement-book link in an easily findable place; deep-diving council and fiscal-year pages raised confirmed coverage from 14 to 114 bodies (about 29.82% of national expenditure) by 2026-12-11. The bodies that remain are disproportionately those whose detail book is paper-only, image-only, or unpublished, so further growth is bounded by publication practice rather than parsing. Coverage statistics must be read with that publication bias in mind: absence from Layer 2 says something about a municipality's publication practice, not about its finances.

### 5.5 Contractor layer: provisional decisions

The following are provisional and await decision: the folder name (`contractors/` vs. `layer3/`); typing partial-affairs associations as `public_body`; restricting scope to the delegation-expenditure section only; recording joint ventures by their lead corporation without assigning the JV a corporate number; the schema version (contractor-layer/0.1-provisional); whether to adopt a bundled `sanction_record` flag; whether to build a prefecture-level Layer 2; and the fiscal-year alignment and edge-granularity rules across tiers (city edges are contract-unit, prefectural edges case-unit, national edges project-unit). The layer is not published, and no part of it should be cited as a rating of any company.

### 5.6 Verification ceiling

As stated in §1.4, the project's checks prove internal consistency and transcription fidelity. They cannot prove that a published figure is true, and the Layer 1 ↔ Layer 1.5 cross-check is between two extractions of one survey, not independent sources.

## 6. Relation to prior work

A survey of comparable efforts (conducted 2026-12-07, checking each candidate's own pages; the Moteki panel, Koukin Map, and the commercial databases below were re-checked against the same pages on 2026-12-10 and the descriptions updated to match) found the following landscape; the Harvester's position is stated as differentiation, not priority.

- **Moteki Yasutoshi, ten-year municipal finance panel (Zenodo).** The closest academic precedent: all 1,741 municipalities, FY2015–FY2024, CSV long-format panel with internal-consistency checks reported as passing for all years. Differences: its source is a single MIC workbook series (one route, hence no cross-route discrepancy surface); expenditure is by purpose only (33 overview indicators + 94 purpose items), with no purpose × nature cross tables and no section-level data; its span (10 years) is longer than the Harvester's five.
- **Koukin Map (Naohiro Yoza).** Drills down to setsu level where books are published, and publishes only data that passes its checks — a philosophy close to this project's. Scope is Okinawa (42 bodies), and it is primarily a viewing service rather than a bulk dataset.
- **Commercial products** (e.g. the Fiscal Statistics Research Institute's settlement-card / settlement-statistics databases) reach survey-table depth over up to 33 years, but are paid, per-body licensed Excel products, with public information suggesting updates stop at FY2021.
- **Official dashboard** (MIC / Digital Agency): a visualisation of the same survey, with a structured-data download; it is a presentation of the relay's output, not an edge collection with discrepancy ledgers.
- **Civic visualisation lineage** ("Where Does My Money Go? Japan" / Spending.jp): budget-based, per-municipality sites; most have disappeared, and the line did not produce a national dataset.

Within the limits of that survey, the Harvester's distinguishing combination is: multi-route edge collection with the resulting cross-route discrepancies kept as ledgers; purpose × nature cross tables for all bodies; section-level data for multiple municipalities across prefectures in a free dataset; and data (CC BY 4.0), code (MIT), and methodology published together.

## 7. Licence and redistribution policy

- Data: **CC BY 4.0**. Code: **MIT**. Author name in distributed code and documents is "Melnus".
- **Published data carries corporate names and corporate numbers only.** Personal names — company representatives, sole proprietors, officials — are kept in the internal research layer and are excluded from publication. This is a deliberate line, drawn for three reasons: (i) verification runs on codes and numbers, so names add noise (including same-name collisions) and no check value; (ii) under Japan's Act on the Protection of Personal Information, already-published personal information remains protected — the Personal Information Protection Commission's Q&A states that information already in the public domain is protected "without distinction from other personal information" (Guidelines Q&A, Q1-5); transcribing published material into a searchable database can constitute "acquisition" of personal information (Guidelines Q&A, Q4-4); and the Commission's FAQ states that the name of a company's representative is personal information within the meaning of Article 2(1) of the Act (PPC FAQ, "representative information"), as is a sole proprietor's name — while corporate numbers are by design public and freely usable; (iii) the line matches the one the National Tax Agency itself draws in its corporate-number publication (and the invoice-issuer publication, which drops sole proprietors' names from its download data). A personal name that is part of a corporate name itself is inseparable from the key and is retained as such. Same-name corporations carry a distinguisher in metadata (e.g. the municipality of the head office), without altering the corporate name.
- A terms-of-use review of the actual source sites (municipal, prefectural, e-Stat, MIC, the RS system, and a national institution's site) found no clause of the form "parts containing personal information may not be redistributed" in the terms pages checked — recorded as "not found", not as "does not exist". The review also found that the municipalities concerned run two regimes in parallel: a restrictive main-site policy and an open-data side (Kashiwa: CC BY 4.0; Chiba Prefecture: PDL 1.0; e-Stat: the Government of Japan Standard Terms of Use; MIC and the RS system: PDL 1.0). The operating rule adopted is to build on data published through the open-data routes, with attribution and modification notices as the licences require. Points that require specialist legal confirmation are listed as such in the project's redistribution notes and are not asserted here.

## 8. Sources for the figures in this paper

- Layer 1 counts, verification breakdown, card-sweep and soundness-ratio results: repository README; `docs/method/METHODOLOGY.md`; `registry/manifest.json`; exception and deviation-candidate ledgers. Layer 1 Parquet conversion (sizes, three-stage verification): manifest key `layer1_parquet`; `layer1/SUMMARY.md`; `layer1/CONVERSION_LOG.md`.
- Layer 1.5 inventories, cross-checks, FY2025 ingestion, unparsed tables: `docs/layers/LAYER15.md`; manifest keys `layer15_estat`, `layer15_parquet` (sizes, cell counts, three-stage verification results).
- Layer 2 pilot and cumulative coverage (pilot phase: 14 bodies; 3.2933% of FY2024 national expenditure; 135 of 277 with book links; 60 attempted / 75 untouched; as of 2026-12-11: 114 bodies, about 29.82%): `docs/layers/LAYER2_PILOT.md`, `docs/layers/LAYER2_BATCH4.md`, manifest keys `layer2_pilot_kashiwa_fy2024`, `layer2_batch*`. Layer 2 Parquet conversion: manifest key `layer2_parquet`; `layer2/SUMMARY.md`; `layer2/CONVERSION_LOG.md`.
- Scale distribution (277 bodies / 65.5%; 543 bodies / 4.8%): `docs/research/STRATEGY.md`.
- Contractor pilot and chain pass 1: working notes under `contractors/` (unpublished; available on request), manifest keys `contractor_layer_pilot`, `contractor_layer_chain_pass1`.
- Prior-work survey: conducted 2026-12-07; survey notes unpublished (available on request).
- Redistribution and personal-information review: working notes under `contractors/` (unpublished; available on request), which record the source sites' terms pages and the primary PPC sources cited in §7 (Guidelines Q&A Q1-5 and Q4-4; PPC FAQ on representatives' information).

---

*Prepared 2026-12-10; published in this repository 2026-12-11; revised 2026-12-11. Figures are as of the dates cited in §8; `STATUS.md` carries current counts.*
