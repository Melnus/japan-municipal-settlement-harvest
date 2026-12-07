#!/usr/bin/env python3
"""Layer 1.5 (agent C): catalog all e-Stat datasets for
地方財政状況調査 個別データ 市町村分 (toukei 00200251),
survey years 2021-2025 (= FY2020-FY2024).

Fetches the dataset listing pages (layout=dataset) with >=1.1s spacing,
single connection, max 2 retries, and writes layer15_work/catalog_all.json.
No file downloads here.
"""
import json
import re
import time
import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
WORK = BASE_DIR / "layer15_work"
WORK.mkdir(exist_ok=True)

YEARS = [2021, 2022, 2023, 2024, 2025]
LIST_URL = (
    "https://www.e-stat.go.jp/stat-search/files?layout=dataset&cycle=7"
    "&year={year}0&month=0&toukei=00200251&tstat=000001077755"
    "&tclass1=000001077756&tclass2=000001077757&tclass3val=0&page={page}"
)
UA = {"User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"}
INTERVAL = 1.15

_last = [0.0]


def get(session, url):
    for attempt in range(3):  # initial + max 2 retries
        wait = INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            r = session.get(url, timeout=90)
            _last[0] = time.time()
            if r.status_code == 200:
                return r
            print(f"  HTTP {r.status_code} for {url} (attempt {attempt+1})", flush=True)
        except requests.RequestException as e:
            _last[0] = time.time()
            print(f"  error {e} (attempt {attempt+1})", flush=True)
        time.sleep(2.0)
    return None


def parse_page(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for art in soup.find_all("article", class_="stat-resource_list-item-dataset"):
        lines = [t for t in art.get_text("\n", strip=True).split("\n") if t]
        title = lines[-1] if lines else ""
        updated = ""
        for j, t in enumerate(lines):
            if t == "公開（更新）日" and j + 1 < len(lines):
                updated = lines[j + 1]
        files = {}
        for a in art.find_all("a", href=lambda h: h and "file-download" in h):
            m = re.search(r"statInfId=([0-9]+)&fileKind=(\d+)", a["href"])
            if m:
                files[m.group(2)] = {
                    "statInfId": m.group(1),
                    "label": a.get_text(strip=True),
                }
        out.append({"title": title, "updated": updated, "files": files})
    return out


def main():
    session = requests.Session()
    session.headers.update(UA)
    catalog = {}
    for year in YEARS:
        records = []
        page = 1
        while True:
            r = get(session, LIST_URL.format(year=year, page=page))
            if r is None:
                print(f"year {year} page {page}: FAILED", flush=True)
                break
            recs = parse_page(r.text)
            print(f"year {year} page {page}: {len(recs)} datasets", flush=True)
            if not recs:
                break
            records.extend(recs)
            page += 1
            if page > 10:
                break
        catalog[str(year)] = records
        print(f"year {year}: total {len(records)}", flush=True)
    out = WORK / "catalog_all.json"
    out.write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
