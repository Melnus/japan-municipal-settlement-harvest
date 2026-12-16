# STATUS — 現在の状態（数字はここが正）

最終更新：2026-12-16

| 層 | 内容 | 状態（2026-12-16時点） |
|---|---|---|
| 第1層 | 財政状況資料集／決算カード | FY2020–FY2024 × 全1,741市町村＝8,705レコード。検算合格8,699／不合格2（伊賀市FY2023・FY2024、供給側1千円差異）／未検証4 |
| 第1.5層 | 地方財政状況調査 個別データ（e-Stat 00200251） | FY2020–FY2025、401,055,483セル。FY2025拡張は62表（5表は2026-12-10統合）。表40総計列の欠落はFY2020–FY2024全年度で訂正済み |
| 第2層 | 決算書 節レベル | FY2024、173団体確定・公開済み（全国歳出の約36.15%）。対象301団体（人口10万以上277＋異常値24）は全着手完了。内訳：確定173／OCR要29（約7.41%）／明細書オンライン非公表94／取得不可5 |
| 第3層 | 委託先名簿 | 設計と柏パイロットまで。着手は第2層の後（レイヤー順） |

公開先：GitHub（正本）／Hugging Face（ミラー、SQL利用向け）／Zenodo（2026-12-16スナップショット、第2層173団体時点。DOI 10.5281/zenodo.25269648、全バージョンDOI 10.5281/zenodo.25078420。旧版2026-12-11・60団体時点はDOI 10.5281/zenodo.25078421）

訂正・追加の履歴は `CHANGELOG.md`。確定団体数の正は本ファイルとREADME。

## Status (English)

Last updated: 2026-12-16

| Layer | Content | State (as of 2026-12-16) |
|---|---|---|
| Layer 1 | Fiscal status compendia / settlement cards | FY2020–FY2024 × all 1,741 municipalities = 8,705 records. Verification: 8,699 pass / 2 fail (Iga City FY2023–FY2024, supply-side ¥1,000 discrepancy) / 4 unverified |
| Layer 1.5 | Local Finance Survey individual data (e-Stat 00200251) | FY2020–FY2025, 401,055,483 cells. FY2025 extension: 62 tables (five integrated 2026-12-10). Table 40 total-column omission corrected for FY2020–FY2024 |
| Layer 2 | Settlement books, section level | FY2024, 173 bodies confirmed and published (about 36.15% of national expenditure). All 301 target bodies (277 with population ≥100,000 plus 24 with anomalous fiscal indicators) have been attempted: 173 confirmed / 29 needing OCR (about 7.41%) / 94 with detail books not published online / 5 unavailable |
| Layer 3 | Contractor lists | Design and Kashiwa pilot only; starts after Layer 2 (layer order) |
