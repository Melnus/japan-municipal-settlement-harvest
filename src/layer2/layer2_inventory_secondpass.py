#!/usr/bin/env python3
"""第2パス（検索エンジン経由の確認）結果とQA修正を layer2_inventory.json に適用する。

- 第1パス（公式サイト内探索）で「未確認」だった41団体について、検索エンジンで
公式ドメイン上の財政公表ページ／決算書PDFを確認し、再分類する。
- QA: 根拠リンクが企業会計（水道・下水道・病院等）の決算書のみだった団体は、
一般会計・特別会計の決算書候補があれば差し替え、無ければ「報告書・概要のみ」
へ降格する（企業会計のみの決算書は本棚卸しの「決算書」に数えない）。
- URLはすべて検索結果・既存候補から逐語的に取得したもののみを使う。
データファイルのダウンロードはしていない（鳥取市のみHEADで実在確認）。
"""
import json
import os
import shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(BASE, "layer2_inventory.json")
BACKUP = os.path.join(BASE, "layer2_inventory_work",
"layer2_inventory_pre_secondpass.json")

CLS_BOOK = "決算書リンクあり"
CLS_REPORT = "報告書・概要のみ"
CLS_COLLECTION = "資料集・カードのみ"
CLS_UNKNOWN = "未確認"

SP = "第2パス（検索エンジン経由）で確認"

# (都道府県, 団体) -> 更新内容
SECOND_PASS = {
# --- 決算書リンクあり ---
("北海道", "函館市"): dict(
cls=CLS_BOOK,
book="https://joruri-cms.city.hakodate.hokkaido.jp/docs/2025082000029/file_contents/kessan-1-10kessansyo.pdf",
ev="https://joruri-cms.city.hakodate.hokkaido.jp/docs/2025082000029/file_contents/kessan-1-10kessansyo.pdf",
text="令和6年度 歳入歳出決算書・決算事項別明細書（PDF）",
year="matched",
reason=f"{SP}：公式ドメイン上で令和6年度歳入歳出決算書・事項別明細書のPDFを確認"),
("東京都", "足立区"): dict(
cls=CLS_BOOK,
book="https://www.gikai-adachi.jp/voices/GikaiDoc/attach/Nittei/Nt7199_01.pdf",
ev="https://www.gikai-adachi.jp/voices/GikaiDoc/attach/Nittei/Nt7199_01.pdf",
text="令和6年度歳入歳出決算書（区議会公式サイト掲載）",
year="matched",
reason=f"{SP}：区役所サイト本体では探索範囲で確認できなかったが、足立区議会の公式サイトで決算書PDFを確認"),
("千葉県", "市原市"): dict(
cls=CLS_BOOK,
book="https://www.city.ichihara.chiba.jp/article?articleId=68dde7d955bddc7f0412ba4a",
ev="https://www.city.ichihara.chiba.jp/article?articleId=68dde7d955bddc7f0412ba4a",
text="令和6年度歳入歳出決算事項別明細書（ダウンロードページ）",
year="matched",
reason=f"{SP}：公式サイトの当該ページを直接取得し、令和6年度歳入歳出決算事項別明細書（全体・一般会計ほか）のダウンロードリンクを確認"),
("茨城県", "つくば市"): dict(
cls=CLS_BOOK,
book="http://www.city.tsukuba.lg.jp/material/files/group/147/6kessan01.pdf",
ev="https://www.city.tsukuba.lg.jp/shisei/joho/zaisei/1002388.html",
text="令和6年度決算書（PDF）",
year="matched",
reason=f"{SP}：財政ページから令和6年度決算書PDFへのリンクを確認"),
("鳥取県", "鳥取市"): dict(
cls=CLS_BOOK,
book="https://www.city.tottori.lg.jp/uploaded/attachment/29402.pdf",
ev="https://www.city.tottori.lg.jp/uploaded/attachment/29402.pdf",
text="令和6年度歳入歳出決算書（PDF）",
year="matched",
reason=f"{SP}：検索結果で確認した公式ドメイン上の決算書PDF。URLの実在はHEADリクエスト（ヘッダのみ、ダウンロードなし）で確認"),
("兵庫県", "加古川市"): dict(
cls=CLS_BOOK,
book="https://www.city.kakogawa.lg.jp/material/files/group/9/R6-sasshi3.pdf",
ev="https://www.city.kakogawa.lg.jp/material/files/group/9/R6-sasshi3.pdf",
text="令和6年度 各会計歳入歳出決算説明書（一般会計事項別明細書を含む）",
year="matched",
reason=f"{SP}：決算説明書の冊子内に一般会計の歳入歳出決算事項別明細書が含まれることを確認"),
("千葉県", "流山市"): dict(
cls=CLS_BOOK,
book="https://www.city.nagareyama.chiba.jp/information/1008311/1008371/1051124.html",
ev="https://www.city.nagareyama.chiba.jp/information/1008311/1008371/1051124.html",
text="歳入歳出決算書（掲載ページ）",
year="matched",
reason=f"{SP}：公式ページに歳入歳出決算書PDFの掲載を確認"),
("茨城県", "日立市"): dict(
cls=CLS_BOOK,
book="https://www.city.hitachi.lg.jp/_res/projects/default_project/_page_/001/017/573/r6kessann.pdf",
ev="https://www.city.hitachi.lg.jp/_res/projects/default_project/_page_/001/017/573/r6kessann.pdf",
text="令和6年度決算書（PDF）",
year="matched",
reason=f"{SP}：公式ドメイン上で令和6年度決算書PDFを確認"),
("埼玉県", "上尾市"): dict(
cls=CLS_BOOK,
book="https://www.city.ageo.lg.jp/uploaded/attachment/112171.pdf",
ev="https://www.city.ageo.lg.jp/page/003113022601.html",
text="令和6年度 一般会計歳入歳出決算書（PDF）",
year="matched",
reason=f"{SP}：「決算の概要」ページの「決算書はこちら」から一般会計歳入歳出決算書PDFを確認"),
("愛知県", "豊川市"): dict(
cls=CLS_BOOK,
book="https://www.city.toyokawa.lg.jp/material/files/group/50/R6kessan.pdf",
ev="https://www.city.toyokawa.lg.jp/material/files/group/50/R6kessan.pdf",
text="令和6年度決算書（一般会計・特別会計）（PDF）",
year="matched",
reason=f"{SP}：公式ドメイン上で令和6年度決算書PDFを確認"),
("静岡県", "焼津市"): dict(
cls=CLS_BOOK,
book="https://www.city.yaizu.lg.jp/documents/14670/202509kessan.pdf",
ev="https://www.city.yaizu.lg.jp/documents/14670/202509kessan.pdf",
text="令和6年度 焼津市歳入歳出決算書（事項別明細書を含む）（PDF）",
year="matched",
reason=f"{SP}：公式ドメイン上で令和6年度歳入歳出決算書（目次に一般会計歳入歳出決算事項別明細書）を確認"),
("東京都", "東村山市"): dict(
cls=CLS_BOOK,
book="https://www.city.higashimurayama.tokyo.jp/smph/shisei/gyozaisei/gyozaisei/kessan.html?fbclid=IwAR0qPWVmdD2UcV-5WcQqApIUpvAKRV7h4jRZah_LZxE5-gmrkstNkHMCCJI",
ev="https://www.city.higashimurayama.tokyo.jp/smph/shisei/gyozaisei/gyozaisei/kessan.html?fbclid=IwAR0qPWVmdD2UcV-5WcQqApIUpvAKRV7h4jRZah_LZxE5-gmrkstNkHMCCJI",
text="決算ページ（令和6年度 歳入歳出決算書PDFへのリンク）",
year="matched",
reason=f"{SP}：公式「決算」ページに令和6年度歳入歳出決算書（PDF）の掲載を確認"),
("埼玉県", "三郷市"): dict(
cls=CLS_BOOK,
book="https://www.city.misato.lg.jp/shiseijoho/zaisei/kessan/6440.html",
ev="https://www.city.misato.lg.jp/shiseijoho/zaisei/kessan/6440.html",
text="決算に関すること（令和6年度三郷市一般会計・特別会計歳入歳出決算書PDFへのリンク）",
year="matched",
reason=f"{SP}：公式ページに令和6年度一般会計・特別会計歳入歳出決算書PDFの掲載を確認"),
("千葉県", "木更津市"): dict(
cls=CLS_BOOK,
book="https://www.city.kisarazu.lg.jp/gyoseijoho/gyozaisei/zaisei_yosan_kessan/7232.html",
ev="https://www.city.kisarazu.lg.jp/gyoseijoho/gyozaisei/zaisei_yosan_kessan/7232.html",
text="決算関係資料（令和6年度 一般会計歳入歳出決算書・事項別明細書へのリンク）",
year="matched",
reason=f"{SP}：公式「決算関係資料」ページに令和6年度決算書一式（事項別明細書を含む）の掲載を確認"),
("埼玉県", "ふじみ野市"): dict(
cls=CLS_BOOK,
book="https://www.city.fujimino.saitama.jp/material/files/group/34/R6_1001.pdf",
ev="https://www.city.fujimino.saitama.jp/material/files/group/34/R6_1001.pdf",
text="令和6年度 ふじみ野市一般会計歳入歳出決算書（PDF）",
year="matched",
reason=f"{SP}：公式ドメイン上で令和6年度一般会計歳入歳出決算書PDFを確認"),
# --- 報告書・概要のみ ---
("京都府", "京都市"): dict(
cls=CLS_REPORT,
ev="https://www2.city.kyoto.lg.jp/somu/bunsyo/kouhou/r0801/0116/0116_2.pdf",
text="財政事情の公表（令和6年度決算の概要を含む）（PDF）",
year="matched",
reason=f"{SP}：財政事情の公表（決算の概要）を確認。決算書そのものへのリンクは確認できなかった"),
("宮城県", "仙台市"): dict(
cls=CLS_REPORT,
ev="https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/documents/r6zaimusyorui.pdf",
text="令和6年度財務書類（PDF）",
year="matched",
reason=f"{SP}：財務書類を確認。決算書そのものへのリンクは確認できなかった"),
("岡山県", "岡山市"): dict(
cls=CLS_REPORT,
ev="https://www.city.okayama.jp/shisei/cmsfiles/contents/0000074/74977/R6kessannogaiyou.pdf",
text="令和6年度決算（案）の概要（PDF）",
year="matched",
reason=f"{SP}：決算（案）の概要を確認。決算書そのものへのリンクは確認できなかった"),
("岡山県", "倉敷市"): dict(
cls=CLS_REPORT,
ev="https://www.city.kurashiki.okayama.jp/cityinfo/finance/1011779/1010784.html",
text="財政資料ページ（令和6年度決算・財政状況資料集・財務書類）",
year="matched",
reason=f"{SP}：財政資料ページで決算資料・財務書類を確認。一般会計の決算書は確認できず（企業会計の決算書のみ）"),
("香川県", "高松市"): dict(
cls=CLS_REPORT,
ev="https://www.city.takamatsu.kagawa.jp/kurashi/shinotorikumi/zaisei/jijo/kohyo.files/R6_gaiyou.pdf",
text="令和6年度決算の概要（PDF）",
year="matched",
reason=f"{SP}：決算の概要を確認。一般会計の決算書は確認できず（下水道事業の決算書のみ）"),
("愛知県", "豊橋市"): dict(
cls=CLS_REPORT,
ev="https://www.city.toyohashi.lg.jp/secure/10520/06zaimushohyou.pdf",
text="令和6年度豊橋市財務諸表（PDF）",
year="matched",
reason=f"{SP}：財務諸表と「決算の状況」を確認。第三者レビューによれば会計課ページに決算付属書（事項別明細書を含む）があるとされるが、本調査では公式リンクを直接確認できなかったため報告書・概要のみとした"),
("三重県", "四日市市"): dict(
cls=CLS_REPORT,
ev="https://www.city.yokkaichi.lg.jp/www/section/1480072586604/index.html",
text="財政課ページ（決算の概要・決算カード）",
year="matched",
reason=f"{SP}：財政課ページで決算の概要・決算カードを確認。決算書そのものへのリンクは確認できなかった"),
("佐賀県", "佐賀市"): dict(
cls=CLS_REPORT,
ev="https://www.city.saga.lg.jp/shisei/gyoseiunei/5/3/index.html",
text="財務諸表ページ",
year="unknown",
reason=f"{SP}：財務諸表の公表ページを確認。決算書そのものへのリンクは確認できなかった"),
("島根県", "松江市"): dict(
cls=CLS_REPORT,
ev="https://www.city.matsue.lg.jp/material/files/group/10/R6zaimusyohyou.pdf",
text="令和6年度財務諸表（PDF）",
year="matched",
reason=f"{SP}：財務諸表を確認。決算書そのものへのリンクは確認できなかった"),
("鳥取県", "米子市"): dict(
cls=CLS_REPORT,
ev="https://www.city.yonago.lg.jp/46775.htm",
text="決算概要ページ",
year="unknown",
reason=f"{SP}：決算の概要ページを確認。決算書そのものへのリンクは確認できなかった"),
("北海道", "北見市"): dict(
cls=CLS_REPORT,
ev="https://www.city.kitami.lg.jp/administration/town/detail.php?content=7086",
text="財政公表ページ（財政状況資料集・決算カード・財務書類・決算状況）",
year="unknown",
reason=f"{SP}：財政公表ページで資料集・カード・財務書類等を確認。決算書そのものへのリンクは確認できなかった"),
("愛媛県", "今治市"): dict(
cls=CLS_REPORT,
ev="https://www.city.imabari.ehime.jp/zaisei/",
text="財政課ページ",
year="unknown",
reason=f"{SP}：財政課ページの存在を確認。決算書そのものへのリンクは確認できなかった"),
("富山県", "高岡市"): dict(
cls=CLS_REPORT,
ev="https://www.city.takaoka.toyama.jp/soshiki/zaiseika/2/1/2/2825.html",
text="財務書類ページ",
year="unknown",
reason=f"{SP}：財務書類の公表ページを確認。決算書そのものへのリンクは確認できなかった"),
("長崎県", "諫早市"): dict(
cls=CLS_REPORT,
ev="https://www.city.isahaya.nagasaki.jp/soshiki/10/1935.html",
text="予算・決算・財政状況ページ（決算総括表・財務書類・財政状況資料集）",
year="unknown",
reason=f"{SP}：決算総括表・財務書類・資料集を確認。決算書そのものへのリンクは確認できなかった"),
("宮城県", "大崎市"): dict(
cls=CLS_REPORT,
ev="https://www.city.osaki.miyagi.jp/material/files/group/2/20_R7_3_teirei_kessan.pdf",
text="令和6年度決算に関する資料（決算概要・決算総覧・決算カード）（PDF）",
year="matched",
reason=f"{SP}：決算に関する資料（概要・総覧・カード）を確認。決算書そのものへのリンクは確認できなかった"),
("埼玉県", "深谷市"): dict(
cls=CLS_REPORT,
ev="https://www.city.fukaya.saitama.jp/material/files/group/6/r6zaimusyohyou.pdf",
text="令和6年度 深谷市財務書類（PDF）",
year="matched",
reason=f"{SP}：財務書類と財政状況の公表を確認。決算書そのものへのリンクは確認できなかった"),
("茨城県", "古河市"): dict(
cls=CLS_REPORT,
ev="https://www.city.ibaraki-koga.lg.jp/soshiki/zaisei/1/16965.html",
text="古河市の決算（過去データ）（決算の状況・決算カード・財政状況資料集）／財務書類",
year="matched",
reason=f"{SP}：決算ページで決算の状況・カード・資料集と財務書類を確認。決算書そのものへのリンクは確認できなかった"),
("滋賀県", "東近江市"): dict(
cls=CLS_REPORT,
ev="https://www.city.higashiomi.shiga.jp/shiseijouhou/zaisei/1004641/1004642/1008179.html",
text="市の財政事情（決算の概要を含む公表）",
year="unknown",
reason=f"{SP}：財政事情の公表（決算の概要を含む）を確認。令和6年度決算書そのものへのリンクは確認できなかった"),
("大阪府", "松原市"): dict(
cls=CLS_REPORT,
ev="https://www.city.matsubara.lg.jp/fs/2/9/9/0/8/7/_/7__6_________.pdf",
text="令和6年度 松原市決算審査意見書（PDF）",
year="matched",
reason=f"{SP}：決算審査意見書と主要施策の成果報告書を確認。決算書そのものへのリンクは確認できなかった"),
("東京都", "昭島市"): dict(
cls=CLS_REPORT,
ev="https://www.city.akishima.lg.jp/_res/projects/default_project/_page_/001/005/288/r6kessan.pdf",
text="財政状況の公表（令和6年度決算の状況）（PDF）",
year="matched",
reason=f"{SP}：財政状況の公表（決算の状況）と財務書類・財政白書を確認。決算書そのものへのリンクは確認できなかった"),
("大阪府", "富田林市"): dict(
cls=CLS_REPORT,
ev="https://www.city.tondabayashi.lg.jp/uploaded/attachment/112031.pdf",
text="令和6年度決算 決算説明資料（各会計決算一覧表を含む）（PDF）",
year="matched",
reason=f"{SP}：決算説明資料（総括表・性質別内訳等）を確認。事項別明細書を含む決算書そのものへのリンクは確認できなかった"),
("埼玉県", "加須市"): dict(
cls=CLS_REPORT,
ev="http://www.city.kazo.lg.jp/material/files/group/8/R6_zaimusyorui.pdf",
text="令和6年度決算 加須市の財務書類（PDF）",
year="matched",
reason=f"{SP}：財務書類を確認。決算書そのものへのリンクは確認できなかった"),
("大阪府", "羽曳野市"): dict(
cls=CLS_REPORT,
ev="https://www.city.habikino.lg.jp/material/files/group/7/R5gairyaku.pdf",
text="統一的な基準による財務書類（概略版）（PDF）",
year="other_year",
reason=f"{SP}：財務書類の公表を確認（検索で直接確認できたのは令和5年度分）。決算書そのものへのリンクは確認できなかった"),
# --- 資料集・カードのみ ---
("兵庫県", "三田市"): dict(
cls=CLS_COLLECTION,
ev="https://www.city.sanda.lg.jp/shisei_joho/gyozaisei/zaisei_yosan_kessan/zaisei_jokyo/9845.html",
text="財政状況資料集ページ／決算カードページ",
year="matched",
reason=f"{SP}：財政状況資料集と決算カードの公表を確認。一般会計の決算書・概要は確認できず（下水道事業会計の決算書は別途あり）"),
# --- 未確認のまま（理由を更新） ---
("熊本県", "八代市"): dict(
cls=CLS_UNKNOWN,
reason="公式サイト内探索に加え検索エンジン経由でも財政ページ・決算書リンクを確認できなかった（検索で得られたのは議会会議録のみ）。公開していないという断定ではない"),
("愛知県", "小牧市"): dict(
cls=CLS_UNKNOWN,
reason="公式サイト内探索に加え検索エンジン経由でも令和6年度の財政公表ページを確認できなかった（検索で確認できた財務書類は令和3年度分まで）。公開していないという断定ではない"),
}

# 根拠差し替え（分類は決算書リンクありのまま）: (都道府県, 団体) -> 候補URL
SWAPS = {
("大阪府", "豊中市"): "https://www.city.toyonaka.osaka.jp/joho/zaisei/kessan/r6kessan/index.files/r6kessansho.pdf",
("大阪府", "岸和田市"): "https://www.city.kishiwada.lg.jp/uploaded/life/274491_694898_misc.pdf",
("三重県", "鈴鹿市"): "https://www.city.suzuka.lg.jp/_res/projects/default_project/_page_/001/006/607/kessan_r06.pdf",
("愛知県", "西尾市"): "https://www.city.nishio.aichi.jp/_res/projects/default_project/_page_/001/003/223/r7kesssansho.pdf",
("埼玉県", "久喜市"): "https://www.city.kuki.lg.jp/shisei/zaisei/zaisei_kessan/1013638.html",
("福岡県", "久留米市"): "https://www.city.kurume.fukuoka.jp/1100keikaku/2070zaisei/3020kessan/4220kessanr07/files/R7sainyukessanjikoubetsu.pdf",
("山形県", "山形市"): "https://www.city.yamagata-yamagata.lg.jp/_res/projects/default_project/_page_/001/016/930/kessansyo-2024.pdf",
}

# 降格（決算書リンクあり -> 報告書・概要のみ）: (都道府県, 団体) -> 候補の選び方
DOWNGRADES = {
("高知県", "高知市"): ("report", "matched", None),
("愛知県", "一宮市"): ("report", "matched", None),
("静岡県", "沼津市"): ("summary", "matched", None),
("北海道", "江別市"): ("summary", "matched", None),
("千葉県", "野田市"): ("report", None,
"https://www.city.noda.chiba.jp/shisei/shisei/zaisei/1022235/index.html"),
}


def main():
    if not os.path.exists(BACKUP):
        shutil.copyfile(OUT_JSON, BACKUP)
    data = json.load(open(OUT_JSON, encoding="utf-8"))
    idx = {(r["prefecture"], r["municipality"]): r for r in data["results"]}

    for key, u in SECOND_PASS.items():
        r = idx[key]
        assert r["classification"] == CLS_UNKNOWN, (key, r["classification"])
        r["classification"] = u["cls"]
        r["verification_method"] = "search_engine_second_pass"
        r["reason"] = u["reason"]
        if u["cls"] != CLS_UNKNOWN:
            r["evidence_page_url"] = u["ev"]
            r["evidence_link_text"] = u["text"]
            r["year_evidence"] = u["year"]
            r["settlement_book_url"] = u.get("book")
        print("second-pass:", key, "->", u["cls"])

    for key, url in SWAPS.items():
        r = idx[key]
        assert r["classification"] == CLS_BOOK, key
        cand = next(c for c in r["candidates"] if c["url"] == url)
        r["settlement_book_url"] = cand["url"]
        r["evidence_page_url"] = cand["source_page"]
        r["evidence_link_text"] = cand["link_text"]
        r["year_evidence"] = cand["year_evidence"]
        r["qa_note"] = ("QA\u3067\u6839\u62e0\u30ea\u30f3\u30af\u3092\u4f01\u696d\u4f1a\u8a08\u306e\u6c7a\u7b97\u66f8\u304b\u3089"
                       "\u4e00\u822c\u4f1a\u8a08\u30fb\u7279\u5225\u4f1a\u8a08\u306e\u6c7a\u7b97\u66f8\u3078\u5dee\u3057\u66ff\u3048\u305f")
        print("swap:", key)

    for key, (kind, year, url) in DOWNGRADES.items():
        r = idx[key]
        assert r["classification"] == CLS_BOOK, key
        if url:
            cand = next(c for c in r["candidates"] if c["url"] == url)
        else:
            cand = next(c for c in r["candidates"]
                        if c["kind"] == kind and c["year_evidence"] == year)
        r["classification"] = CLS_REPORT
        r["settlement_book_url"] = None
        r["evidence_page_url"] = cand["source_page"]
        r["evidence_link_text"] = cand["link_text"]
        r["year_evidence"] = cand["year_evidence"]
        r["reason"] = ("\u4f01\u696d\u4f1a\u8a08\u306e\u6c7a\u7b97\u66f8\u30ea\u30f3\u30af\u306f\u3042\u308b\u304c\u3001"
                       "\u4e00\u822c\u4f1a\u8a08\u30fb\u7279\u5225\u4f1a\u8a08\u306e\u6c7a\u7b97\u66f8\u306f\u63a2\u7d22\u7bc4\u56f2\u3067\u78ba\u8a8d\u3067\u304d\u305a\u3001"
                       + cand["kind_label"] + "\u3092\u78ba\u8a8d")
        r["qa_note"] = "QA\u3067\u4f01\u696d\u4f1a\u8a08\u306e\u307f\u306e\u6c7a\u7b97\u66f8\u3092\u6839\u62e0\u3068\u3057\u3066\u3044\u305f\u305f\u3081\u964d\u683c\u3057\u305f"
        print("downgrade:", key)

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    from collections import Counter
    print(Counter(r["classification"] for r in data["results"]))


if __name__ == "__main__":
    main()
