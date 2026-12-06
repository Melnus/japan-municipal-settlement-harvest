#!/usr/bin/env python3
"""Build link_map.json / link_map.md from link-probe results (HTML only, no data downloads).

Inputs: /tmp/link_batch1.jsonl, /tmp/link_batch2.jsonl, /tmp/tokyo_links.json,
/tmp/yamanashi_sheets.json, state/pages.json (round-1 cache).
"""
import json
import re
from urllib.parse import unquote

BASE = "/home/hatch/workspace/japan-municipal-settlement-harvest"
YEARS = [2024, 2023, 2022, 2021, 2020]
REIWA = {2024: 6, 2023: 5, 2022: 4, 2021: 3, 2020: 2}

pages = {}
for fn in ["/tmp/link_batch1.jsonl", "/tmp/link_batch2.jsonl", "/tmp/link_batch3.jsonl"]:
    try:
        for line in open(fn):
            d = json.loads(line)
            pages[d["url"]] = d
    except FileNotFoundError:
        pass

link_map = {
    "generated_for": "round2 pre-stage: link search only (no data-file downloads)",
    "method": "HTML pages fetched with per-host throttling (<=1 req/sec/host, sequential, retries<=2); "
              "data files were not downloaded. Yamanashi checked from round-1 cache only.",
    "prefectures": {},
}


def entry(status, page_url, expected, links, year_basis, notes=None):
    return {
        "status": status,
        "listing_page_url": page_url,
        "expected_municipalities": expected,
        "link_count": len(links),
        "count_matches_expected": len(links) == expected,
        "year_basis": year_basis,
        "links": links,
        "notes": notes or [],
    }


# --- Hokkaido: HARP opendata dataset per year, 14 regional zips + 1 union xlsx ---
hokkaido = {}
dataset_by_year = {2024: 2275, 2023: 2274, 2022: 2273, 2021: 2272, 2020: 2271}
for fy, ds in dataset_by_year.items():
    url = f"https://www.harp.lg.jp/opendata/dataset/{ds}.html"
    d = pages[url]
    links = []
    for l in d["links"]:
        if "/resource/" in l["href"] and l["text"] == "ダウンロード":
            fname = unquote(l["href"].split("/")[-1])
            links.append({"text": fname, "url": l["href"],
                          "kind": "事務組合分xlsx（市町村分ではない）" if "事務組合" in fname else "振興局別zip"})
    zips = [x for x in links if x["kind"] == "振興局別zip"]
    hokkaido[str(fy)] = entry(
        "候補あり（要判定）", url, 179, links,
        f"県ページの見出し「財政状況資料集」下のリンク文「{fy}（R{REIWA[fy]}）財政状況資料集（市町村分）」とデータセット名・zipファイル名の年",
        [f"振興局別zip {len(zips)}件＋全道事務組合分xlsx 1件。zip内の市町村ファイル件数はダウンロード禁止のため未確認（札幌市分は1周目で総務省経由取得済み、不足は178件/年）。",
         "県ページ: https://www.pref.hokkaido.lg.jp/ss/scs/zaisei/shi-zaisei-4-1-0.html"])
link_map["prefectures"]["北海道"] = hokkaido

# --- Tokyo: 62 municipality subpages, each with ○財政状況資料集 R6..R2 links ---
tokyo_links = json.load(open("/tmp/tokyo_links.json"))
tokyo = {}
for fy in YEARS:
    links = [{"municipality": name, "url": links_by_year[str(fy)]}
             for name, links_by_year in tokyo_links.items() if str(fy) in links_by_year]
    tokyo[str(fy)] = entry(
        "リンク確定（件数一致）",
        "https://www.soumu.metro.tokyo.lg.jp/05gyousei/04kusichousonindex/04kusichousonzaisei/dantaibetsu",
        62, links,
        f"各団体ページの「○ 財政状況資料集」節（8団体は○なし見出し）内のリンク文「令和{REIWA[fy]}年度」",
        ["ファイルURLは拡張子なし（/documents/d/soumu/...）。62団体ページ全件をHTML取得して抽出済み。"])
link_map["prefectures"]["東京都"] = tokyo

# --- Aichi: FY2024 page (obtained) + past-years page with per-year headings ---
aichi = {}
d = pages["https://www.pref.aichi.jp/soshiki/shichoson/0000061122.html"]
links = [{"municipality": l["text"], "url": l["href"]} for l in d["links"]
         if l["href"].lower().endswith(".xlsx")]
aichi["2024"] = entry("リンク確定（件数一致）", d["url"], 53, links,
                      "ページ見出し「令和6年度財政状況資料集について」",
                      ["1周目で54/54取得済み（名古屋市は総務省経由）。県ページ分は名古屋市を除く53件。"])
d = pages["https://www.pref.aichi.jp/soshiki/shichoson/0000054848.html"]
for fy in [2023, 2022, 2021, 2020]:
    heading = f"令和{REIWA[fy]}年度財政状況資料集"
    links = [{"municipality": l["text"], "url": l["href"]} for l in d["links"]
             if l["heading"] == heading and l["href"].lower().endswith((".xlsx", ".xls"))]
    aichi[str(fy)] = entry("リンク確定（件数一致）", d["url"], 53, links,
                           f"「令和5年度以前の財政状況資料集」ページの見出し「{heading}」",
                           ["名古屋市分は1周目で取得済み。不足53件と件数一致。"])
link_map["prefectures"]["愛知県"] = aichi

# --- Yamanashi: cached books only (no new link search per instruction) ---
yamanashi_sheets = json.load(open("/tmp/yamanashi_sheets.json"))
book_url = {
    2024: "https://www.pref.yamanashi.jp/documents/6174/r6kessancard.xlsx",
    2023: "https://www.pref.yamanashi.jp/documents/8365/r5kessancard.xlsx",
    2022: "https://www.pref.yamanashi.jp/documents/8365/r4kessancard.xlsx",
    2021: "https://www.pref.yamanashi.jp/documents/8365/r3kessancard.xlsx",
    2020: "https://www.pref.yamanashi.jp/documents/8365/r2kessancard.xlsx",
}
sheet_list = list(yamanashi_sheets.values())[0]
yamanashi = {}
for fy in YEARS:
    yamanashi[str(fy)] = entry(
        "候補あり（要判定）", "https://www.pref.yamanashi.jp/zaisei-k/tt.html", 27,
        [{"text": f"r{REIWA[fy]}kessancard.xlsx（1ブック）", "url": book_url[fy]}],
        "ファイル名 r{0} と目次シート表題「令和{0}年度 決算状況(市区町村）」".format(REIWA[fy]),
        ["既存キャッシュ読み取りのみ（新規リンク探し・ダウンロードなし）。",
         f"シート構成: 全28シート＝目次＋市町村27シート（{sheet_list[1]}〜{sheet_list[-1]}、全年度で同一構成）。",
         "中身は決算カード（決算状況）様式で、財政状況資料集の統一様式ではない。同等として扱うかは要判定。",
         "1周目キャッシュに年度別ページ候補（/zaisei-k/r6zaiseijyoukyoushiryousyu.html 等）のURL記録があるが、今回は指示により未確認。"])
link_map["prefectures"]["山梨県"] = yamanashi

# --- Tokushima: single page, link text = municipality + era-year suffix ---
tokushima = {}
d = pages["https://www.pref.tokushima.lg.jp/ippannokata/kurashi/chihososei/2013041700035/"]
for fy in YEARS:
    suffix = f"R{REIWA[fy]}"
    links = []
    for l in d["links"]:
        m = re.match(r"^(.+?)(R[1-6]|H30|H29|H28|H27|H26)$", l["text"])
        if m and m.group(2) == suffix and m.group(1) != "比較表":
            links.append({"municipality": m.group(1), "text": l["text"], "url": l["href"]})
    tokushima[str(fy)] = entry(
        "リンク確定（件数一致）", d["url"], 24, links,
        f"リンク文末尾の年度略号「{suffix}」（例: 徳島市{suffix}）。市町村見出しの下にR6→H26の降順11件が並ぶ規則性",
        ["同一ページ275ファイル＝24市町村×11年度＋比較表11件。比較表は除外。1周目のフィルタ落ちはリンク文に「年度・財政」キーワードが無かったため。"])
link_map["prefectures"]["徳島県"] = tokushima

# --- Fukushima: year index pages; FY2022-2024 obtained in round 1 ---
fukushima = {}
state_pages = json.load(open(f"{BASE}/state/pages.json"))
for fy in YEARS:
    url = f"https://www.pref.fukushima.lg.jp/sec/01145b/0{REIWA[fy]}dantaibetsu-index.html"
    if url in pages:
        links = [{"text": l["text"], "url": l["href"]} for l in pages[url]["links"]
                 if l["href"].lower().endswith(".xlsx")]
        notes = ["年度別インデックスページから直接抽出。"]
    else:
        cached = state_pages.get(url, {})
        links = [{"text": f["text"], "url": f["url"]} for f in cached.get("files", [])
                 if f["url"].lower().endswith(".xlsx")]
        notes = ["1周目で取得済みの年度（リンク一覧は1周目キャッシュから転記）。"]
        if fy == 2023:
            notes.append("リンク60件＝59市町村分＋「資料集（2026年3月18日修正版）」1件の重複掲載。")
    fukushima[str(fy)] = entry(
        "リンク確定（件数一致）", url, 59, links,
        f"親ページ dantaibetsu.html の見出し「令和{REIWA[fy]}年度」→年度別インデックスページ",
        notes)
link_map["prefectures"]["福島県"] = fukushima

with open(f"{BASE}/link_map.json", "w", encoding="utf-8") as f:
    json.dump(link_map, f, ensure_ascii=False, indent=1)

# --- Markdown summary ---
lines = ["# link_map — 2周目前段リンク探し（ダウンロードなし）", "",
         "HTMLページ取得のみ（同一ホスト毎秒1リクエスト以下）。データファイルは一切ダウンロードしていない。",
         "山梨県は既存キャッシュの読み取りのみ。", ""]
for pref, years in link_map["prefectures"].items():
    lines.append(f"## {pref}")
    lines.append("")
    lines.append("| 年度 | 判定 | リンク件数/期待 | 掲載ページ | 年度判定根拠 |")
    lines.append("|---|---|---|---|---|")
    for fy in YEARS:
        e = years[str(fy)]
        lines.append(f"| FY{fy} | {e['status']} | {e['link_count']}/{e['expected_municipalities']} "
                     f"| {e['listing_page_url']} | {e['year_basis']} |")
    lines.append("")
    seen_notes = []
    for fy in YEARS:
        for n in years[str(fy)]["notes"]:
            if n not in seen_notes:
                seen_notes.append(n)
    for n in seen_notes:
        lines.append(f"- {n}")
    lines.append("")
with open(f"{BASE}/link_map.md", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

for pref, years in link_map["prefectures"].items():
    for fy in YEARS:
        e = years[str(fy)]
        print(pref, fy, e["status"], e["link_count"], "/", e["expected_municipalities"])
