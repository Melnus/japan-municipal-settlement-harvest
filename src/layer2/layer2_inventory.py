#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Layer-2 inventory (Phase C, Group 1): publication status of settlement
books (決算書 / 歳入歳出決算事項別明細書) on official municipal sites.

For each group=1 target in layer2_targets.json (277 municipalities,
population >= 100,000, FY2024 basis), this script checks — at LINK level
only — what kind of settlement documents the official site links to:

  決算書リンクあり       a link to the settlement book itself (PDF etc.)
  報告書・概要のみ       report / summary (incl. 財務書類) links only
  資料集・カードのみ     財政状況資料集 / 決算カード links only
  未確認                 fiscal page unreachable, or no document link
                         found within the explored range (reason recorded;
                         "not found" is never asserted as "not published")

No data files are downloaded: only HTML pages are fetched (via
src/link_probe.py, which refuses data-file URLs), plus sitemap.xml
(a page-discovery document, not a data file). Text-layer presence of
PDFs is NOT judged (impossible without downloading the files).

Official-site starting URLs come from the NICT local-government URL
list (https://astrec.nict.go.jp/mediadata/lg-url.txt), saved under
layer2_inventory_work/nict_lg_url.txt — URLs are never guessed.

Rate discipline (project rule): >=1.1 s between request starts per host
(enforced by link_probe.throttle + a per-host lock here), retries <= 2,
modest global parallelism (default 6 workers, distinct hosts).

Resumable: results are appended to layer2_inventory.json after every
municipality; already-classified municipalities are skipped on rerun.

Usage:
  python3 src/layer2_inventory.py [--limit N] [--workers 6]
  python3 src/layer2_inventory.py --report   # rebuild .md from .json

By Melnus.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import unquote, urlparse
from xml.etree import ElementTree

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "src"))
import link_probe  # noqa: E402  throttled, cached, HTML-only fetch

FY = 2024
OUT_JSON = os.path.join(BASE, "layer2_inventory.json")
OUT_MD = os.path.join(BASE, "layer2_inventory.md")
WORK = os.path.join(BASE, "layer2_inventory_work")

DATA_EXT = (".xlsx", ".xls", ".xlsb", ".pdf", ".zip", ".csv", ".doc", ".docx",
            ".ppt", ".pptx")
FOLLOW_KEYWORDS = ("財政", "決算", "予算", "財政状況", "決算カード",
                   "財政状況資料集", "財務書類", "財政情報", "財政局", "会計管理",
                   "会計室", "財政部", "財務部")
# Top pages of large-city sites often expose no fiscal link directly; the
# fiscal pages hang under the 市政 (municipal administration) category or
# the HTML sitemap. Short category labels are followed one level from the
# top page only.
CATEGORY_WORDS = ("市政情報", "市政", "区政情報", "町政情報", "村政情報",
                  "行政情報", "情報公開", "市の財政", "財政・税務")
MAX_PAGES = 40

CLS_BOOK = "決算書リンクあり"
CLS_REPORT = "報告書・概要のみ"
CLS_COLLECTION = "資料集・カードのみ"
CLS_UNKNOWN = "未確認"

# --- per-host serialisation on top of link_probe's throttle -----------------
_host_locks = {}
_host_locks_guard = threading.Lock()


def host_lock(host):
    with _host_locks_guard:
        return _host_locks.setdefault(host, threading.Lock())


def fetch(url):
    with host_lock(urlparse(url).netloc):
        return link_probe.fetch(url)


# --- document classification --------------------------------------------------
def classify_link(text, heading, url):
    """Return (kind, label) or None. kind in book/report/summary/collection/card.

    Classification is driven by the link TEXT (the section heading alone is
    too noisy: unrelated links sit under fiscal headings). The text must
    itself be fiscal, or the URL path must carry a fiscal token.
    Book = the settlement book itself: the words 決算書 or 事項別明細書
    (歳入歳出決算事項別明細書). A bare 明細書 does NOT qualify — financial
    statements (財務書類) have their own 附属明細書, which is not the
    settlement book.
    """
    u = unquote(urlparse(url).path).lower()
    if not ("決算" in text or "財政" in text or "財務" in text
            or "kessan" in u or "zaisei" in u):
        return None
    if "財務書類" in text and "決算書" not in text and "事項別明細書" not in text:
        return ("report", "財務書類")
    if ("決算書" in text or "事項別明細書" in text
            or "kessansyo" in u or "kessansho" in u):
        return ("book", "決算書")
    if "財政状況資料集" in text or "zaiseijoukyou" in u or "zaiseijokyo" in u:
        return ("collection", "財政状況資料集")
    if "決算カード" in text or "kessancard" in u or "kessan_card" in u:
        return ("card", "決算カード")
    if "財務書類" in text or "zaimusyorui" in u or "zaimushorui" in u:
        return ("report", "財務書類")
    if "報告書" in text and "決算" in text or "houkokusyo" in u or "hokokusyo" in u:
        return ("report", "決算報告書")
    if ("決算概要" in text or "決算の概要" in text or "決算について" in text
            or "決算状況" in text or "決算の状況" in text
            or ("gaiyou" in u or "gaiyo" in u) and "kessan" in u):
        return ("summary", "決算概要")
    return None


def year_evidence(text, heading, url):
    """'matched' (FY2024 / 令和6年度), 'other_year', or 'unknown'."""
    rw = FY - 2018
    for field in (text or "", heading or ""):
        if re.search(rf"令和\s*{rw}\s*年度", field) or re.search(rf"{FY}\s*年度", field) \
                or re.search(rf"(?<![A-Za-z0-9])R\s*{rw}(?![0-9])", field, re.I):
            return "matched"
        if re.search(r"令和\s*\d+\s*年度", field) or re.search(r"20\d{2}\s*年度", field):
            return "other_year"
    u = unquote(urlparse(url).path).lower()
    if re.search(rf"(?<![0-9])r{rw:02d}(?![0-9])", u) or re.search(rf"(?<![0-9])r{rw}(?![0-9])", u):
        return "matched"
    if re.search(r"(?<![0-9])r\d{1,2}(?![0-9])", u):
        return "other_year"
    return "unknown"


# --- sitemap ------------------------------------------------------------------
def sitemap_candidate_urls(origin):
    """Fetch sitemap.xml (discovery document only) and return same-host URLs
    whose path hints at fiscal/settlement content."""
    import requests
    found = []
    for path in ("/sitemap.xml", "/sitemap_index.xml"):
        url = origin + path
        host = urlparse(url).netloc
        with host_lock(host):
            link_probe.throttle(host)
            try:
                r = requests.get(url, timeout=20, headers={
                    "User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"})
            except requests.RequestException:
                continue
        if r.status_code != 200 or b"<loc>" not in r.content[:200000]:
            continue
        try:
            root = ElementTree.fromstring(r.content)
        except ElementTree.ParseError:
            continue
        locs = [e.text.strip() for e in root.iter() if e.tag.endswith("}loc") and e.text]
        for loc in locs:
            p = unquote(urlparse(loc).path).lower()
            if any(k in p for k in ("kessan", "zaisei", "yosan", "finance",
                                    "fiscal", "settlement")):
                found.append(loc)
        if found:
            break
    return found[:8]


# --- per-municipality inventory ----------------------------------------------
def inventory_one(target, start_url):
    rec = {
        "prefecture": target["prefecture"],
        "municipality": target["area"],
        "municipality_code": target.get("municipality_code"),
        "resident_population": target.get("resident_population"),
        "official_site_url": start_url,
        "official_site_source": "NICT自治体URL一覧 (astrec.nict.go.jp/mediadata/lg-url.txt)",
        "classification": CLS_UNKNOWN,
        "evidence_page_url": None,
        "settlement_book_url": None,
        "evidence_link_text": None,
        "year_evidence": None,
        "pages_fetched": 0,
        "reason": None,
    }
    origin = f"{urlparse(start_url).scheme}://{urlparse(start_url).netloc}"
    import heapq, itertools
    _seq = itertools.count()
    queue = []

    def enqueue(url, depth, via_sitemap, prio):
        heapq.heappush(queue, (prio, next(_seq), url, depth, via_sitemap))

    enqueue(start_url, 0, False, 0)
    # sitemap-derived fiscal pages are queued at depth 1
    for u in sitemap_candidate_urls(origin):
        enqueue(u, 1, False, 0)
    seen = set()
    hosts = {urlparse(start_url).netloc}
    candidates = []  # (kind, url, text, heading, source_page, year_ev)
    fiscal_pages = []
    any_ok = False
    while queue and rec["pages_fetched"] < MAX_PAGES:
        _prio, _n, url, depth, via_sitemap = heapq.heappop(queue)
        url = url.split("#")[0]
        if url in seen:
            continue
        seen.add(url)
        res = fetch(url)
        rec["pages_fetched"] += 1
        is_sitemap_page = "サイトマップ" in (res.get("title") or "")
        if res.get("status") == 200:
            any_ok = True
            final_host = urlparse(res.get("final_url") or url).netloc
            hosts.add(final_host)
            if any(k in (res.get("title") or "") for k in FOLLOW_KEYWORDS):
                fiscal_pages.append(url)
        for lnk in res.get("links", []):
            href = lnk["href"].split("#")[0]
            if urlparse(href).scheme not in ("http", "https"):
                continue
            text, heading = lnk.get("text", ""), lnk.get("heading", "")
            cls = classify_link(text, heading, href)
            is_data = urlparse(href).path.lower().endswith(DATA_EXT)
            is_page = urlparse(href).path.lower().endswith((".html", ".htm", "/")) \
                or urlparse(href).path == ""
            if cls and (is_data or is_page):
                candidates.append({
                    "kind": cls[0], "kind_label": cls[1], "url": href,
                    "link_text": text[:120], "heading": heading[:80],
                    "source_page": url,
                    "year_evidence": year_evidence(text, heading, href),
                })
            if is_data or urlparse(href).netloc not in hosts or href in seen:
                continue
            blob = text + heading
            if "サイトマップ" in text and depth <= 1:
                enqueue(href, 1, True, 1)
            elif depth == 0 and len(text) <= 12 \
                    and any(w == text or w in text for w in CATEGORY_WORDS):
                enqueue(href, 1, False, 2)
            elif any(k in blob for k in FOLLOW_KEYWORDS) \
                    and (depth < 3 or is_sitemap_page):
                enqueue(href, depth + 1, via_sitemap or is_sitemap_page, 0)
    # de-dup candidates by url
    uniq = {}
    for c in candidates:
        uniq.setdefault(c["url"], c)
    candidates = list(uniq.values())
    rec["candidates_total"] = len(candidates)
    _kind_rank = {"book": 0, "report": 1, "summary": 2, "collection": 3, "card": 4}
    _yr_rank = {"matched": 0, "unknown": 1, "other_year": 2}
    candidates.sort(key=lambda c: (_kind_rank[c["kind"]],
                                   _yr_rank[c["year_evidence"]], c["url"]))
    rec["candidates"] = candidates[:40]

    _ent_pat = re.compile(r"水道|下水道|企業会計|病院事業|公営企業|土地開発公社|事業報告書・決算書|決算書・事業報告書")

    def pick(kind_order):
        pool = [c for c in candidates if c["kind"] in kind_order]
        # prefer FY-matched, then unknown-year, then other-year.
        # For books, general-account books outrank enterprise-account
        # (water/sewer/hospital) or related-organization books regardless
        # of year: an enterprise-only book must not be the sole evidence
        # for CLS_BOOK when a general book exists (QA fix, 2026-12-06).
        rank = {"matched": 0, "unknown": 1, "other_year": 2}

        def ent_pen(c):
            if c["kind"] != "book":
                return 0
            return 1 if _ent_pat.search(c["link_text"] or "") else 0

        pool.sort(key=lambda c: (kind_order.index(c["kind"]), ent_pen(c),
                                 rank[c["year_evidence"]], c["url"]))
        return pool[0] if pool else None

    book = pick(["book"])
    if book:
        rec["classification"] = CLS_BOOK
        rec["settlement_book_url"] = book["url"]
        rec["evidence_page_url"] = book["source_page"]
        rec["evidence_link_text"] = book["link_text"]
        rec["year_evidence"] = book["year_evidence"]
        return rec
    rep = pick(["report", "summary"])
    if rep:
        rec["classification"] = CLS_REPORT
        rec["evidence_page_url"] = rep["source_page"]
        rec["evidence_link_text"] = rep["link_text"]
        rec["year_evidence"] = rep["year_evidence"]
        rec["reason"] = f"{rep['kind_label']}へのリンクは確認できたが、探索範囲内では決算書へのリンクは見当たらなかった"
        return rec
    col = pick(["collection", "card"])
    if col:
        rec["classification"] = CLS_COLLECTION
        rec["evidence_page_url"] = col["source_page"]
        rec["evidence_link_text"] = col["link_text"]
        rec["year_evidence"] = col["year_evidence"]
        rec["reason"] = f"{col['kind_label']}へのリンクのみ確認でき、探索範囲内では決算書・報告書・概要へのリンクは見当たらなかった"
        return rec
    if not any_ok:
        rec["reason"] = "公式サイトのトップページに到達できなかった（HTTPエラー／接続失敗）"
    elif not fiscal_pages and not candidates:
        rec["reason"] = "トップページ到達はできたが、探索範囲内（財政系キーワード辿り＋サイトマップ）で財政・決算ページを確認できなかった"
    else:
        rec["reason"] = "財政・決算系ページには到達したが、探索範囲内では決算書・報告書・概要・資料集・決算カードへのリンクを確認できなかった"
    return rec


# --- report -------------------------------------------------------------------
def build_report(data):
    from collections import Counter
    counts = Counter(r["classification"] for r in data["results"])
    total = len(data["results"])
    lines = [
        "# 第2層・第1群 決算書公開状況の棚卸し（フェーズC）",
        "",
        "全国決算Harvester 第2層の先行棚卸し。対象は `layer2_targets.json` の "
        f"group=1（人口10万以上、FY{FY}基準）全{total}団体。",
        "各団体の公式サイトで、決算書（歳入歳出決算書／決算事項別明細書など"
        "節レベルを含む文書）の公開状況を**リンク確認レベル**で分類した。",
        "",
        "注意：",
        "- データファイル（PDF等）はダウンロードしていない。HTMLページの取得と"
        "リンクの確認までであり、**PDFのテキスト層の有無はこの棚卸しでは判定していない**"
        "（ダウンロードしないと判定できないため）。",
        "- 「未確認」は「公開していない」という断定ではない。探索範囲内で確認"
        "できなかったことを、理由付きで記録したものである。",
        "- 公式サイトURLの起点はNICT自治体URL一覧"
        "（https://astrec.nict.go.jp/mediadata/lg-url.txt）。URLの推測生成はしていない。",
        "- 探索方法：トップページ＋財政系キーワードでのリンク辿り（深さ3まで）"
        "＋トップページのカテゴリ系リンク・サイトマップページ・sitemap.xml由来の"
        "財政系ページ。同一ホスト開始間隔1.1秒以上、リトライ最大2回。",
        "- 第1パスで「未確認」となった団体には、検索エンジン経由の第2パス確認を"
        "実施した（2026-12-06）。第2パスで再分類した団体はJSONの "
        "`verification_method` に `search_engine_second_pass` と記録している。",
        "- 企業会計（水道・下水道・病院等）や関係団体のみの決算書は「決算書リンクあり」"
        "に数えない。一般会計・特別会計の歳入歳出決算書／決算事項別明細書を根拠とする"
        "（QAで該当5団体を降格、7団体の根拠リンクを一般会計の決算書へ差し替え）。",
        "",
        "## 集計",
        "",
        "| 分類 | 団体数 | 割合 |",
        "|---|---:|---:|",
    ]
    for cls in (CLS_BOOK, CLS_REPORT, CLS_COLLECTION, CLS_UNKNOWN):
        n = counts.get(cls, 0)
        lines.append(f"| {cls} | {n} | {n / total * 100:.1f}% |" if total else f"| {cls} | {n} | - |")
    lines += ["", "## 団体別一覧", "",
              "| 都道府県 | 団体 | 分類 | 根拠ページ／決算書リンク |",
              "|---|---|---|---|"]
    for r in data["results"]:
        link = r.get("settlement_book_url") or r.get("evidence_page_url") or ""
        extra = f"（{r['reason']}）" if r["classification"] == CLS_UNKNOWN and r.get("reason") else ""
        lines.append(f"| {r['prefecture']} | {r['municipality']} | {r['classification']} | {link}{extra} |")
    lines += ["", "By Melnus.", ""]
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    if args.report:
        data = json.load(open(OUT_JSON, encoding="utf-8"))
        print(build_report(data))
        return 0

    targets_all = json.load(open(os.path.join(BASE, "layer2_targets.json"),
                                 encoding="utf-8"))
    g1 = [t for t in targets_all["targets"] if t.get("group") == 1]
    url_map = json.load(open(os.path.join(WORK, "nict_map.json"), encoding="utf-8"))

    done = {}
    if os.path.exists(OUT_JSON):
        prev = json.load(open(OUT_JSON, encoding="utf-8"))
        done = {(r["prefecture"], r["municipality"]): r for r in prev["results"]}
    todo = []
    for t in g1:
        key = (t["prefecture"], t["area"])
        if key in done:
            continue
        start = url_map.get(f"{t['prefecture']}|{t['area']}")
        if not start:
            done[key] = {
                "prefecture": t["prefecture"], "municipality": t["area"],
                "municipality_code": t.get("municipality_code"),
                "resident_population": t.get("resident_population"),
                "official_site_url": None, "classification": CLS_UNKNOWN,
                "evidence_page_url": None, "settlement_book_url": None,
                "evidence_link_text": None, "year_evidence": None,
                "pages_fetched": 0,
                "reason": "NICT自治体URL一覧に公式サイトURLの掲載がなかった",
                "candidates": [],
            }
            continue
        todo.append((t, start))
    if args.limit:
        todo = todo[:args.limit]
    print(f"targets={len(g1)} done={len(done)} todo={len(todo)}", file=sys.stderr)

    save_lock = threading.Lock()

    def save():
        results = [done[(t["prefecture"], t["area"])] for t in g1
                   if (t["prefecture"], t["area"]) in done]
        data = {"phase": "C", "layer": 2, "group": 1, "fiscal_year_basis": FY,
                "generated_by": "src/layer2_inventory.py",
                "note": "リンク確認レベルの棚卸し。データファイルは未取得のため、"
                        "テキスト層の有無は判定していない。",
                "results": results}
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        return data

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(inventory_one, t, s): t for t, s in todo}
        n = 0
        for fut in as_completed(futs):
            t = futs[fut]
            try:
                rec = fut.result()
            except Exception as e:  # never swallow: record as 未確認 with reason
                rec = {"prefecture": t["prefecture"], "municipality": t["area"],
                       "municipality_code": t.get("municipality_code"),
                       "resident_population": t.get("resident_population"),
                       "official_site_url": url_map.get(f"{t['prefecture']}|{t['area']}"),
                       "classification": CLS_UNKNOWN, "evidence_page_url": None,
                       "settlement_book_url": None, "evidence_link_text": None,
                       "year_evidence": None, "pages_fetched": 0,
                       "reason": f"探索中に例外: {type(e).__name__}: {e}",
                       "candidates": []}
            with save_lock:
                done[(t["prefecture"], t["area"])] = rec
                n += 1
                if n % 10 == 0 or n == len(todo):
                    save()
                print(f"[{n}/{len(todo)}] {t['prefecture']} {t['area']}: "
                      f"{rec['classification']}", file=sys.stderr)
    data = save()
    print(build_report(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
