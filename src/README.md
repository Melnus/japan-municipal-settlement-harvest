# src/ — 収集・解析・検証スクリプト

このフォルダには、総務省・都道府県・各市町村の公表資料から決算データを収集し、解析・検証してJSON化するまでの全工程で実際に使ったPythonスクリプトを収録しています。収録データ（`data/`、`layer2/`）は、これらのスクリプトの実行結果です。

## フォルダ構成

- `layer1/` … 第1層（資料集・決算カード）の探索・取得・解析・補完
- `layer15/` … 第1.5層（e-Stat地方財政状況調査）の取得・解析
- `layer2/` … 第2層（決算書・節レベル）の棚卸し・抽出・検証
- `parquet/` … 全層のParquet変換と3段検証

スクリプトは各フォルダ内で実行する前提です（フォルダ内の相互import）。

## パイプライン全体の流れ

1. **探索** — 国の統計→県の統計→市の統計の順に降りる階層ルーチンで、対象年度の資料へのリンクを先に確認します（`discovery.py`、`link_probe.py`、`inventory_crawl.py`）。
2. **取得** — リンクが確認できた資料を、ホストごとのレート制限を守ってダウンロードし、原ファイルを保管します（`full_run.py`、`mic_card_fetch.py`、`layer15_fetch*.py`、第2層の `layer2_batch*_fetch.py`）。
3. **解析** — 資料の形式ごとにパーサを分けて機械可読化します。第1層は資料集Excel／PDF（`parse_xlsx.py`、`parse_pdf.py`）、決算カード（`mic_card.py` ほか）、第1.5層はe-Statの調査表Excel（`layer15_parse*.py`）、第2層は決算書PDFの座標ベース解析（`layer2_kashiwa.py`、`layer2_general.py` とバッチ別ドライバ）。
4. **検証** — 決算書自身の算術（内訳の合計＝総額、第2層では節→目→項→款の積み上げ＝印刷合計）で全件を検算し、合格したものだけを確定データとします（`layer2_validate.py`、各ドライバ内蔵の検証、`card_sweep.py` の経路間照合）。
5. **補完・照合** — 欠けた項目は、定義を照合できた別出典からのみ補完し、出典をレコードに記録します（`supplement_card_fields.py`、`supplement_designated_city_codes.py`）。出典同士が食い違う場合は補正せず、両値を台帳に記録します。

例外処理の周回（round2 / round3）や、個別団体の経路（tier3_*）のスクリプトも、実際に使ったものをそのまま残しています。

## 主要スクリプト一覧

### 探索・棚卸し

| ファイル | 役割 |
|---|---|
| `discovery.py` | 国→県→市の階層探索ルーチン（文書種別の優先順位付き） |
| `link_probe.py` | リンクのみの事前確認（HTMLだけ取得し、データファイルは落とさない） |
| `build_link_map.py` | リンク確認結果から link_map を構築 |
| `inventory_crawl.py` | 各県の財政資料ページの棚卸し（形式・年度・配布形態） |
| `layer2_inventory.py` / `layer2_inventory_secondpass.py` | 第2層対象団体の決算書公開状況の棚卸し（公式サイト探索＋第2パス確認） |

### 第1層（資料集・決算カード）

| ファイル | 役割 |
|---|---|
| `full_run.py` | 第1層の全数取得・解析の本実行（47都道府県×FY2020–FY2024、レート制限付き） |
| `parse_xlsx.py` | 資料集Excelの辞書式パーサ（行ラベル駆動） |
| `parse_pdf.py` | 資料集PDFのパーサ（総括表ページで分割） |
| `append_manifest.py` | 実行結果の manifest への追記と集計表の出力 |
| `mic_card_probe.py` / `mic_card_fetch.py` / `mic_card_inspect.py` / `mic_card.py` | 総務省「市町村決算カード」経路の探索・取得・照合・統合 |
| `card_sweep.py` / `card_sweep_report.py` | 決算カード全数での既存レコード再照合（スイープ）と逸脱台帳の生成 |

### 例外処理（round2 / round3 / tier3）

| ファイル | 役割 |
|---|---|
| `round2.py` / `round2_residual.py` / `round2_residual_links.py` | 2周目：リンク確認済み経路の回収と、残差分の機械的再処理 |
| `round2_chiba2020.py` / `round2_toyama2023.py` | 個別の回収経路（千葉FY2020、富山FY2023のWayback経由） |
| `round3.py` | 3周目：残った欠落・検算不一致の個別処理 |
| `tier3_itoshima.py` / `tier3_edogawa.py` / `tier3_nago.py` / `tier3_betsukai.py` / `tier3_higashiyoshino.py` | 市町村自身の公表資料から統合した個別団体の経路 |

### 第1.5層（e-Stat 地方財政状況調査 個別データ）

| ファイル | 役割 |
|---|---|
| `layer15_inventory.py` / `layer15_inventory_c.py` / `layer15_catalog.py` | e-Statデータセットの一覧取得と統合棚卸し |
| `layer15_fetch.py` / `layer15_fetch_b.py` / `layer15_fetch_c.py` | 調査表Excelの取得（優先表／年度分担／非優先表） |
| `layer15_parse.py` / `layer15_parse_b.py` | 調査表Excelの解析と layer15 JSON の構築 |

### 第2層（決算書・節レベル）

| ファイル | 役割 |
|---|---|
| `layer2_kashiwa.py` | 柏市パイロットの適応アダプタ（pdfplumberの単語座標で列を同定） |
| `layer2_general.py` | 汎化アダプタ（他団体向け。様式差を較正オプションで吸収） |
| `layer2_validate.py` | 第2層の内部検算（節→目→項→款の積み上げと印刷合計の照合） |
| `layer2_batch1_fetch.py` / `layer2_batch1_run.py` | バッチ1（上位30団体）の取得と実行 |
| `layer2_batch2_fetch.py` / `layer2_batch2_run.py` / `layer2_batch2_task2_run.py` | バッチ2（URL確定分の取得・実行と、検算不一致分の較正リトライ） |
| `layer2_batch3_run.py` | バッチ3（頁頭文脈行・ヘッダ断片の読み飛ばし等の追加オプション） |
| `layer2_batch4_fetch.py` / `layer2_batch4_run.py` / `layer2_batch4_ab_run.py` | バッチ4（未着手30団体の取得・実行と、パーサ拡張トラック） |
| `layer2_batch4_ocr_run.py` | バッチ4 OCRトラック（スキャン・グリフ化け団体のOCR経路） |
| `layer2_normalize_validation.py` | 検証JSONの書式統一（layer2-validation/1.0 への正規化） |
| `layer2_filter_problems.py` | parse_problems の見出しノイズ内訳の併記 |

### 補完

| ファイル | 役割 |
|---|---|
| `supplement_card_fields.py` | カード由来レコードの世帯数補完（国勢調査の総世帯数と定義照合のうえ接続） |
| `supplement_designated_city_codes.py` | 政令市20市の団体コード補完（総務省コード表との名称照合） |

## 前提ツール

- Python 3（標準ライブラリのほか `requests`、`openpyxl`、`pdfplumber`、`beautifulsoup4` を使用）
- `pdftotext` / `pdftoppm`（poppler-utils）：PDFのテキスト抽出と画像化
- `tesseract`（日本語データ `jpn` を含む）：OCRトラックのみ

## 動かすときの注意

- スクリプトは本プロジェクトの作業ディレクトリ構成（`sources_*`、`data/`、`layer2/` 等）を前提に書かれており、そのままでは他の環境で動きません。パイプラインの再現というより、収集・検証の手順そのものを記録・公開するためのものです。一部のスクリプトには実行環境に依存する絶対パスが含まれます。
- 公開サイトへのアクセスは、同一ホストへのリクエスト開始間隔1.1秒以上・同時接続1本・リトライ最大2回を守る実装になっています。再実行する場合もこの作法を維持してください。
- 数値を出典の合計に合わせに行く補正は、どのスクリプトでも行いません。食い違いは台帳に記録する設計です（`docs/method/METHODOLOGY.md` 参照）。
