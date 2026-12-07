# 決算カード全数照合 — 逸脱候補台帳（フェーズB）

作成日: 2026-12-06 / 作成: Melnus（src/card_sweep.py + src/card_sweep_report.py）

## 照合方法

- 照合層: 総務省「市町村決算カード」県別ブック（年度ページ card-21〜card-25 = FY2020〜FY2024、全47都道府県）。取得は full_run.fetch 経由（同一ホスト開始間隔1.1秒以上・同時接続1本・リトライ最大2回）。
- 抽出: round2.parse_kessan_card_sheet（実証済みパーサ）を全市町村シートに適用。キーは prefecture + fiscal_year + area（既存レコードの municipality_code を台帳に併記）。
- 既存レコード（data/、第1層）は読み取りのみ。**一切上書き・修正していない。** 本台帳は逸脱「候補」の記録であり、訂正ではない。
- 区別基準: 金額・人口（千円・人、整数公表）は差があれば実差異。小数1位公表の比率・面積は |差|<=0.05 を丸め差 (rounding_only) とし実差異に数えない。財政力指数（小数2位）は |差|<=0.005 を丸め差。片側 null（カード「−」等）と数値の食い違いは実差異 (value_vs_blank)。世帯数は決算カードに無いため照合対象外。

## サマリ

- 取得ブック: 240 件（失敗: 0 件 ）
- 照合したブック: 240 件 / パースしたシート: 8705 件
- 既存レコード総数: 8705 件
- 照合できたレコード: 8705 件（カバー率 100.0%）
- 全項目完全一致: 8694 件（照合分の 99.87%）
- 丸め差のみのレコード: 4 件
- **逸脱候補レコード: 7 件**（差異項目のべ 15 件）
- 差異種別: {'value_vs_blank': 11, 'value_mismatch': 4}
- カードにあって既存に無いシート: 0 件
- カードで照合できなかった既存レコード: 0 件
- ブック年度とシート内宣言年度の不一致: 0 件

### 項目別 差異件数（レコード単位・実差異＋丸め差）

| 項目 | 件数 |
|---|---|
| revenue_total_check_thousand_yen | 4 |
| real_debt_service_ratio | 3 |
| resident_population_reiwa_year | 2 |
| total_area_km2 | 2 |
| future_burden_ratio | 1 |
| real_balance_thousand_yen | 1 |
| standard_fiscal_scale_thousand_yen | 1 |
| financial_capability_index | 1 |

## 既知の食い違い（官報）

- 長野県 辰野町 FY2022 将来負担比率: 既存レコード **4.1** vs 官報告示 **「−」**。カード照合でも同項目が検出された（カード値 None）。官報告示でも「−」であり、既存レコード値 4.1 との食い違いは二重に裏付けられる。

## 逸脱候補（レコード別）

### 兵庫県 朝来市 FY2021（団体コード 282251）

出典ブック: sources_mic_card/FY2021_hyogo_card1.xlsx / シート: 26朝来市 / URL: https://www.soumu.go.jp/main_content/000873418.xlsx

| 項目 | 既存値 | カード値 | 種別 |
|---|---|---|---|
| resident_population_reiwa_year | None | 2022 | value_vs_blank |
| revenue_total_check_thousand_yen | None | 22607618 | value_vs_blank |

### 長野県 辰野町 FY2022（団体コード 203823）

出典ブック: sources_mic_card/FY2022_nagano_card1.xlsx / シート: 35辰野町 / URL: https://www.soumu.go.jp/main_content/000937077.xlsx

| 項目 | 既存値 | カード値 | 種別 |
|---|---|---|---|
| real_debt_service_ratio | 7.4 | 6.8 | value_mismatch |
| future_burden_ratio | 4.1 | None | value_vs_blank |

### 千葉県 鴨川市 FY2023（団体コード 122238）

出典ブック: sources_mic_card/FY2023_chiba_card1.xlsx / シート: 22鴨川市 / URL: https://www.soumu.go.jp/main_content/000998944.xlsx

| 項目 | 既存値 | カード値 | 種別 |
|---|---|---|---|
| real_debt_service_ratio | 9.9 | 9.8 | value_mismatch |

### 熊本県 水上村 FY2023（団体コード 435074）

出典ブック: sources_mic_card/FY2023_kumamoto_card1.xlsx / シート: 40水上村 / URL: https://www.soumu.go.jp/main_content/000999006.xlsx

| 項目 | 既存値 | カード値 | 種別 |
|---|---|---|---|
| real_debt_service_ratio | 11.7 | 12.1 | value_mismatch |

### 沖縄県 名護市 FY2023（団体コード 472093）

出典ブック: sources_mic_card/FY2023_okinawa_card1.xlsx / シート: 6名護市 / URL: https://www.soumu.go.jp/main_content/000999014.xlsx

| 項目 | 既存値 | カード値 | 種別 |
|---|---|---|---|
| total_area_km2 | 210.94 | 210.8 | value_mismatch |
| revenue_total_check_thousand_yen | None | 52016777 | value_vs_blank |

### 北海道 猿払村 FY2024（団体コード 015113）

出典ブック: sources_mic_card/FY2024_hokkaido_card2.xlsx / シート: 114猿払村 / URL: https://www.soumu.go.jp/main_content/001063947.xlsx

| 項目 | 既存値 | カード値 | 種別 |
|---|---|---|---|
| resident_population_reiwa_year | None | 2025 | value_vs_blank |
| revenue_total_check_thousand_yen | None | 6266066 | value_vs_blank |

### 福岡県 糸島市 FY2024（団体コード 402303）

出典ブック: sources_mic_card/FY2024_fukuoka_card1.xlsx / シート: 29糸島市 / URL: https://www.soumu.go.jp/main_content/001064025.xlsx

| 項目 | 既存値 | カード値 | 種別 |
|---|---|---|---|
| real_balance_thousand_yen | None | 1261789 | value_vs_blank |
| standard_fiscal_scale_thousand_yen | None | 22772771 | value_vs_blank |
| financial_capability_index | None | 0.57 | value_vs_blank |
| total_area_km2 | None | 215.69 | value_vs_blank |
| revenue_total_check_thousand_yen | None | 48585544 | value_vs_blank |

> **解決済み（2026-12-07）**: 上記5項目は、総務省決算カード原典に加え、e-Stat個別データ02表・福岡県「財政指標（確報値）」・再計算検算の複数経路で一致を確認したうえで補完した。検証の詳細は `supplement_itoshima_result.json`、レコード側の来歴は `supplement_sources` を参照。この表はスイープ時点（2026-12-06）の記録として保持する。
