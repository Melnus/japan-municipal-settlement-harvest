#!/usr/bin/env python3
"""Layer 1.5 inventory crawler for e-Stat 地方財政状況調査 個別データ (00200251), 市町村分.

Crawls the dataset listing pages (layout=dataset) for a survey year and writes
an inventory JSON: table number/name, statInfId, published (updated) date,
and available download formats (fileKind + file type).

Rate rule: >=1.1s between request starts, single connection, max 2 retries.
"""
import json
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

BASE = "https://www.e-stat.go.jp"
LIST_URL = (
    BASE + "/stat-search/files?page={page}&layout=dataset&cycle=7&year={year}0"
    "&month=0&toukei=00200251&tstat=000001077755&tclass1=000001077756"
    "&tclass2=000001077757&tclass3val=0"
)
HEADERS = {"User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"}
MIN_INTERVAL = 1.1

_last_start = [0.0]


def fetch(url):
    for attempt in range(3):  # initial + max 2 retries
        wait = MIN_INTERVAL - (time.time() - _last_start[0])
        if wait > 0:
            time.sleep(wait)
        _last_start[0] = time.time()
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
            if r.status_code == 200:
                return r
            print(f"  HTTP {r.status_code} for {url} (attempt {attempt+1})", file=sys.stderr)
        except requests.RequestException as e:
            print(f"  error {e} (attempt {attempt+1})", file=sys.stderr)
    return None


def parse_page(html):
    soup = BeautifulSoup(html, "lxml")
    items = []
    for art in soup.select("article.stat-resource_list-item-dataset"):
        title_a = art.select_one("a.js-data")
        if title_a is None:
            continue
        stat_inf_id = title_a.get("data-value")
        spans = [s.get_text(strip=True) for s in title_a.select("span.stat-separator")]
        spans = [s for s in spans if s]
        if len(spans) >= 2:
            table_no, table_name = spans[0], "".join(spans[1:])
        elif spans:
            table_no, table_name = None, spans[0]
        else:
            table_no, table_name = None, title_a.get_text(strip=True)
        text = art.get_text(" ", strip=True)
        m = re.search(r"公開（更新）日\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", text)
        pub_date = m.group(1) if m else None
        m2 = re.search(r"調査年月\s*([0-9]{4}年)", text)
        survey_year_label = m2.group(1) if m2 else None
        downloads = []
        for a in art.select("a[href*='file-download']"):
            href = a.get("href", "")
            mk = re.search(r"fileKind=(\d+)", href)
            downloads.append({
                "fileKind": int(mk.group(1)) if mk else None,
                "file_type": a.get("data-file_type"),
                "file_id": a.get("data-file_id"),
                "url": BASE + href,
            })
        # view format (e.g. PDF for 作成要領) may appear as a detail label
        items.append({
            "table_no_raw": table_no,
            "table_name": table_name,
            "statInfId": stat_inf_id,
            "survey_year_label": survey_year_label,
            "published_or_updated_date": pub_date,
            "downloads": downloads,
            "formats": sorted({d["file_type"] for d in downloads if d["file_type"]}),
        })
    # total pages like "1/3ページ"
    m = re.search(r"(\d+)\s*/\s*(\d+)\s*ページ", soup.get_text(" ", strip=True))
    total_pages = int(m.group(2)) if m else 1
    return items, total_pages


def main():
    survey_year = sys.argv[1]  # e.g. 2025
    out_path = sys.argv[2]
    fiscal_year = int(survey_year) - 1
    all_items = []
    page = 1
    total_pages = None
    while total_pages is None or page <= total_pages:
        url = LIST_URL.format(page=page, year=survey_year)
        print(f"fetch page {page}: {url}")
        r = fetch(url)
        if r is None:
            print(f"FAILED page {page}", file=sys.stderr)
            break
        items, tp = parse_page(r.text)
        total_pages = tp
        print(f"  {len(items)} datasets, total_pages={tp}")
        for it in items:
            it["listing_page"] = page
        all_items.extend(items)
        page += 1
    out = {
        "source": "e-Stat 地方財政状況調査 個別データ (政府統計コード 00200251) 市町村分・調査表",
        "survey_year": int(survey_year),
        "fiscal_year": fiscal_year,
        "listing_url_template": LIST_URL.format(page="{page}", year=survey_year),
        "pages_crawled": (page - 1),
        "dataset_count": len(all_items),
        "datasets": all_items,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"wrote {out_path}: {len(all_items)} datasets")


if __name__ == "__main__":
    main()
