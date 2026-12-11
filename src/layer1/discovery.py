#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tiered discovery routine for the nationwide settlement harvest.

Design: SEARCH_ROUTINE.md. The routine descends in granularity:

  Tier 1  national   MIC (総務省) per-year index of 財政状況資料集.
  Tier 2  prefecture the prefecture's own municipal-materials page
                     (links recorded in source_map.json).
  Tier 3  municipal  the municipality's own site. Municipal sites are NOT
                     uniform (small municipalities lack the staff capacity
                     to publish in the unified format), so this tier
                     searches by document vocabulary, in priority order:
                       1. 報告書 (settlement report)
                       2. 概要   (settlement summary)
                       3. 資料集 / 決算カード (collection / settlement card)
                       4. 決算書 / 財務書類 / その他
                     If neither a report nor a summary (nor any other
                     machine-readable primary document) is found, the
                     municipality is treated as having no capacity to
                     produce such data itself: no primary publication
                     will appear, and the target is marked
                     `derived_eligible` so that a later, separate step
                     may allocate values from prefecture-level (Tier 2)
                     data. Derived values live in a separate layer, are
                     never mixed with sourced records, and never count
                     as verified (see SEARCH_ROUTINE.md).

DRY RUN by default: this module only fetches HTML pages (via
link_probe.fetch, which refuses data-file URLs and enforces the rate
rule: >=1.1 s between request starts per host, sequential, retries <= 2)
and outputs candidate document links. It never downloads data files.

Output (JSON): one object per target:
  {municipality, prefecture, fiscal_year, tier, start_url,
   pages_fetched: [{url, status, error}],
   candidates: [{tier, doc_type, priority, url, link_text, heading,
                 source_page, year_evidence}],
   outcome: "found" | "not_found" | "unreachable",
   derived_eligible: bool,
   derived: {layer, counts_as_verified} | null}

Usage:
  python3 src/discovery.py municipal --name 柏市 --prefecture 千葉県 \
      --fy 2024 --start-url https://www.city.kashiwa.lg.jp/ --out out.json
  python3 src/discovery.py prefecture --prefecture 千葉県 --fy 2024 --out out.json
  python3 src/discovery.py national --fy 2024 --out out.json
  python3 src/discovery.py batch --targets targets.json --out out.json

By Melnus.
"""
import argparse
import json
import os
import re
import sys
from urllib.parse import unquote, urlparse

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "src"))
import link_probe  # noqa: E402  (fetch: throttled, cached, HTML-only)

DATA_EXT = (".xlsx", ".xls", ".xlsb", ".pdf", ".zip", ".csv", ".doc", ".docx")
FOLLOW_KEYWORDS = ("財政", "決算", "予算", "財政状況", "市町村財政", "決算カード", "財政状況資料集")

# --- document classification -------------------------------------------------
# (doc_type, japanese label, match predicate over link text+heading+url)
# Priority is tier-relative; see priority_for().
def classify(text, heading, url):
    blob = f"{text} {heading}"
    u = unquote(urlparse(url).path).lower()
    if "財政状況資料集" in blob or "zaiseijoukyou" in u or "shiryou" in u and "zaisei" in u:
        return "collection"          # 資料集
    if "決算カード" in blob or "kessancard" in u or "kessan_card" in u:
        return "settlement_card"     # 決算カード
    if "報告書" in blob or "houkokusyo" in u or "hokokusyo" in u:
        return "report"              # 報告書
    if "概要" in blob or "gaiyou" in u or "gaiyo" in u:
        return "summary"             # 概要
    if "決算書" in blob:
        return "settlement_book"     # 決算書
    if "財務書類" in blob or "zaimusyorui" in u:
        return "financial_statements"  # 財務書類
    if "決算" in blob or "財政" in blob:
        return "other"               # その他 (fiscal context only)
    return None


def priority_for(tier, doc_type):
    """Lower = higher priority. Municipal tier follows the user's order:
    報告書 > 概要 > 資料集・決算カード類 > 決算書・財務書類 > その他."""
    if tier == 3:
        return {"report": 1, "summary": 2, "collection": 3, "settlement_card": 3,
                "settlement_book": 4, "financial_statements": 4, "other": 9}[doc_type]
    if tier == 2:
        return {"collection": 1, "settlement_card": 2, "report": 3, "summary": 4,
                "settlement_book": 5, "financial_statements": 5, "other": 9}[doc_type]
    return {"collection": 1, "settlement_card": 2, "report": 3, "summary": 4,
            "settlement_book": 5, "financial_statements": 5, "other": 9}[doc_type]


# --- fiscal-year evidence ----------------------------------------------------
def reiwa(fy):
    return fy - 2018  # FY2024 -> 令和6


def _year_in_text(s, fy):
    """Year verdict from one text field. Bare calendar years in URLs are
    NOT evidence (an upload path like /2022/04/ is not a fiscal year)."""
    rw = reiwa(fy)
    for pat in (rf"令和\s*{rw}\s*年度", rf"(?<![A-Za-z0-9])R\s*{rw}(?![0-9])",
                rf"{fy}\s*年度", rf"FY\s*{fy}"):
        m = re.search(pat, s, re.IGNORECASE)
        if m:
            return "matched", m.group(0)
    m = re.search(r"令和\s*\d+\s*年度", s) or re.search(r"20\d{2}\s*年度", s) \
        or re.search(r"(?<![A-Za-z0-9])R\s*\d{1,2}(?![0-9])", s, re.IGNORECASE)
    if m:
        return "other_year", m.group(0)
    return "unknown", None


def year_evidence(text, heading, url, fy):
    """Return 'matched' | 'other_year' | 'unknown' plus the matched string.
    Evidence is taken from the link text first, then the section heading,
    then year tokens in the URL path (r06 / reiwa6 style only)."""
    for field in (text, heading):
        verdict, hit = _year_in_text(field or "", fy)
        if verdict != "unknown":
            return verdict, hit
    u = unquote(urlparse(url).path).lower()
    rw = reiwa(fy)
    for pat in (rf"(?<![0-9])r{rw:02d}(?![0-9])", rf"(?<![0-9])r{rw}(?![0-9])",
                rf"reiwa\s*{rw}"):
        m = re.search(pat, u)
        if m:
            return "matched", m.group(0)
    m = re.search(r"(?<![0-9])r\d{1,2}(?![0-9])", u)
    if m:
        return "other_year", m.group(0)
    return "unknown", None


# --- crawl -------------------------------------------------------------------
def discover(target, max_pages=10, max_depth=2):
    tier = target["tier"]
    fy = target["fy"]
    start = target["start_url"]
    host = urlparse(start).netloc
    queue = [(start, 0)]
    seen_pages = set()
    pages_fetched = []
    candidates = {}
    while queue and len(pages_fetched) < max_pages:
        url, depth = queue.pop(0)
        url = url.split("#")[0]  # fragment variants are the same page
        if url in seen_pages:
            continue
        seen_pages.add(url)
        res = link_probe.fetch(url)
        pages_fetched.append({"url": url, "status": res.get("status"),
                              "error": res.get("error")})
        for lnk in res.get("links", []):
            href = lnk["href"].split("#")[0]
            if urlparse(href).scheme not in ("http", "https"):
                continue
            doc_type = classify(lnk["text"], lnk.get("heading", ""), href)
            is_data = urlparse(href).path.lower().endswith(DATA_EXT)
            if doc_type and (is_data or urlparse(href).path.lower().endswith((".html", ".htm", "/"))):
                ev, ev_str = year_evidence(lnk["text"], lnk.get("heading", ""), href, fy)
                if href not in candidates:
                    candidates[href] = {
                        "tier": tier, "doc_type": doc_type,
                        "priority": priority_for(tier, doc_type),
                        "url": href, "link_text": lnk["text"],
                        "heading": lnk.get("heading", ""),
                        "source_page": url,
                        "year_evidence": ev, "year_evidence_text": ev_str,
                    }
            # follow HTML index pages within the same host
            if (depth < max_depth and not is_data
                    and urlparse(href).netloc == host and href not in seen_pages
                    and any(k in (lnk["text"] + lnk.get("heading", "")) for k in FOLLOW_KEYWORDS)):
                queue.append((href, depth + 1))
    cand = sorted(candidates.values(), key=lambda c: (c["priority"], c["url"]))
    # "Usable" requires positive fiscal-year evidence: a candidate whose
    # year is unknown or belongs to another year does not count as found
    # (same discipline as the harvest itself: verify year + municipality
    # before integration). Unknown/other-year candidates are still listed.
    usable = [c for c in cand if c["year_evidence"] == "matched"
              and c["priority"] < 9]
    if pages_fetched and all(p["status"] != 200 for p in pages_fetched):
        outcome = "unreachable"
    elif usable:
        outcome = "found"
    else:
        outcome = "not_found"
    # A municipality with no usable primary document at Tier 3 has no
    # capacity to produce the data itself (no machine-readable primary
    # publication appears); mark it for the derived layer instead of
    # treating the value as zero or missing-at-random.
    derived_eligible = (tier == 3 and outcome == "not_found")
    return {
        "municipality": target.get("name"), "prefecture": target.get("prefecture"),
        "fiscal_year": fy, "tier": tier, "start_url": start,
        "pages_fetched": pages_fetched, "candidates": cand,
        "outcome": outcome,
        "derived_eligible": derived_eligible,
        "derived": ({"layer": "derived", "counts_as_verified": False,
                     "method": "prefecture_allocation",
                     "basis": None,
                     "note": "No primary document found at municipal tier; "
                             "values, if derived later, must be allocated from "
                             "Tier-2 prefecture data in the derived layer only."}
                    if derived_eligible else None),
    }


# --- tier entry points -------------------------------------------------------
def mic_index_url(fy):
    return f"https://www.soumu.go.jp/iken/zaisei/jyoukyou_shiryou/r{reiwa(fy):02d}/index.html"


def prefecture_start_url(prefecture):
    sm = json.load(open(os.path.join(BASE, "source_map.json")))
    for p in sm["prefectures"]:
        if p["prefecture"] == prefecture:
            return p["page_url"]
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("municipal", "prefecture", "national", "batch"):
        sp = sub.add_parser(name)
        sp.add_argument("--name")
        sp.add_argument("--prefecture")
        sp.add_argument("--fy", type=int)
        sp.add_argument("--start-url")
        sp.add_argument("--targets")
        sp.add_argument("--out", required=True)
        sp.add_argument("--max-pages", type=int, default=10)
        sp.add_argument("--max-depth", type=int, default=2)
    args = ap.parse_args()

    targets = []
    if args.cmd == "batch":
        targets = json.load(open(args.targets))
    elif args.cmd == "municipal":
        targets = [{"tier": 3, "name": args.name, "prefecture": args.prefecture,
                    "fy": args.fy, "start_url": args.start_url}]
    elif args.cmd == "prefecture":
        url = prefecture_start_url(args.prefecture)
        if not url:
            print(f"no source_map page for {args.prefecture}", file=sys.stderr)
            return 1
        targets = [{"tier": 2, "name": None, "prefecture": args.prefecture,
                    "fy": args.fy, "start_url": url}]
    elif args.cmd == "national":
        targets = [{"tier": 1, "name": None, "prefecture": None,
                    "fy": args.fy, "start_url": mic_index_url(args.fy)}]

    results = []
    for t in targets:
        r = discover(t, max_pages=t.get("max_pages", args.max_pages),
                     max_depth=t.get("max_depth", args.max_depth))
        results.append(r)
        print(f"[{r['outcome']}] tier{r['tier']} {r.get('prefecture') or ''} "
              f"{r.get('municipality') or ''} FY{r['fiscal_year']}: "
              f"{len(r['candidates'])} candidates", file=sys.stderr)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
