# CONTRIBUTING — 手伝ってくれる人へ

全国市町村・決算ハーベスト（japan-municipal-settlement-harvest）への貢献ガイドです。

English summary: Pull requests are welcome. The most useful help right now is
OCR/extraction of the 29 Layer 2 bodies whose detail books are online but
image-only, rechecking the 94 bodies whose detail books were not online,
name audits for glyph-recovered bodies, and improvements to the prefecture
pages/map. See the prefecture map at
https://melnus.github.io/japan-municipal-settlement-harvest/ for where help
is needed. The data rules below (never adjust numbers, record both values,
null for absent, provenance always, no personal names) are not negotiable.
If unsure, open an issue first.

---

このプロジェクトは、日本の全1,741市町村の決算を末端の公表資料から集め、決算書自身の算術（合計＝内訳の和、円単位）で検証して機械可読なParquetデータベースにする試みです。興味を持ってくれたら、プルリクエスト歓迎です。

どこまで進んでいて、どこが空いているかは、要約ページの都道府県別地図が一番早いです。

- 要約ページ（地図）：https://melnus.github.io/japan-municipal-settlement-harvest/
- 現在の数字の正本：[STATUS.md](STATUS.md)（2026-12-16時点：第2層は対象301団体に全着手、確定173団体・全国FY2024歳出の約36.15%）
- 出典リスト：[SOURCES.md](SOURCES.md)
- 方法とルール：[docs/method/METHOD.md](docs/method/METHOD.md)、[docs/method/RULES.md](docs/method/RULES.md)

## 今、手伝いが効くところ

1. **OCRプールの29団体**（約7.41%）：事項別明細書自体はオンライン公開済みですが、画像のみ・アウトライン文字のみでテキスト抽出できません。OCRや転写で節レベルまで起こし、節→目→項→款の積み上げが印刷合計と円単位で一致すれば確定に入ります。対象団体は県別ページの状態一覧（「OCR待ち」）で確認できます。
2. **明細書オンライン非公表94団体の再確認**：着手時点では明細書がオンラインに無かった団体です。後から公開されることがあるので、財政ページ・議会資料・決算特別委員会資料を再確認して見つけたら教えてください（見つからなければ、その確認自体も記録として価値があります）。
3. **名称監査**：グリフ層（CIDグリフマップ・置換暗号テキスト層）から目・節名称を復元した団体（盛岡市・つくば市・東広島市・伊丹市・柏原市・夕張市など、団体別注記は [SOURCES.md](SOURCES.md)）は、金額は円単位で確定していますが低頻度の名称に類似グリフの取り違えが残る可能性があります。原書と突き合わせた訂正歓迎です。
4. **県別ページ・地図の改善**：表示や生成スクリプト（`src/site/build_prefecture_pages.py`）の改善。
5. **第3層（委託先名簿）**：第2層の委託料行から受取先を辿る層です。市町村の委託先名簿から始める設計で、まだ設計と柏市パイロットまで。着手前に issue で相談してください。

## 守ってほしいルール

データの信頼性はこのルールで成り立っています。ここは譲れません。

- **数字を合計に合わせに行かない。** 積み上げと印刷合計が食い違ったら、補正せず両方の値を記録してください（印刷側の不一致は実在します）。
- **無い項目は null。** 推測で埋めないでください。公表記録が無いことは、ゼロでも隠蔽でも不存在の証明でもありません。そのまま記録してください。
- **出典を必ず記録する。** 原書名・原書URL・抽出方法を残してください（[SOURCES.md](SOURCES.md) の形式が参考になります）。
- **「無い」と判定する前に奥まで見る。** 前付けの数ページが白紙でも明細は奥にあることがあります。財政年度別ページ→議会資料→決算特別委員会→オープンデータの順に探し、確認した深さを記録してください。
- **取得は礼儀正しく。** 公的サイトへのアクセスは1ホストあたり概ね1リクエスト/秒以下、低並列、リトライは最大2回まで。
- **公開データに個人名を入れない。** 法人名＋法人番号までです（法人名に含まれる人名はそのまま）。個人名は公開層に入れません。
- **エラーを握り潰さない。** 抽出できなかった頁・行は、無かったことにせず記録してください。

## 送り方

- 第2層の団体追加は、結果JSONと検証情報（`layer2-validation/1.0` 形式。既存団体の検証ファイルが実例です）を添えてプルリクエストしてください。収録条件は、歳入・歳出とも節→目→項→款の積み上げが印刷合計と円単位で一致することです。一致しない場合は、両値を記録した上で issue で相談してください。
- 訂正もプルリクエスト歓迎です。公開済みデータの訂正は [CHANGELOG.md](CHANGELOG.md) に範囲と理由を記録します（黙って差し替えません）。
- 迷ったら、まず issue を立ててください。作業が重なる前に声をかけてもらえると助かります。

## ライセンス

データは CC BY 4.0、コードは MIT です。プルリクエストの内容も同じライセンスで公開されることに同意したものとして扱います。

— Melnus

## 情報提供

地元の決算書（紙・PDF）の写真や、明細書の所在の情報提供はこちら: https://github.com/Melnus/japan-municipal-settlement-harvest/issues/new?template=info-provision.yml
