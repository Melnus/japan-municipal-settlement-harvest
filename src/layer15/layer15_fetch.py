#!/usr/bin/env python3
"""Layer 1.5 fetcher: downloads priority tables (Excel, fileKind=0) from e-Stat
for the survey years given on the command line, saving originals under
sources_layer15/ and appending to layer15_work/fetch_log_a.json.

Priority tables: 02, 04, 05 (all parts), 07-13 cross series (all parts),
14 (all parts), 20 (all parts; the only table whose name contains 目的別).

Rate rule: >=1.1s between request starts, single connection, max 2 retries.
fileKind mapping verified 2026-12-06 by binary inspection:
  fileKind=0 -> Excel .xlsx (PK zip), fileKind=1 -> CSV (Shift_JIS).
"""
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone, timedelta

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "sources_layer15")
LOG_PATH = os.path.join(ROOT, "layer15_work", "fetch_log_a.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"}
MIN_INTERVAL = 1.1
PRIORITY_TABLES = {"02", "04", "05", "07", "08", "09", "10", "11", "12", "13", "14", "20"}

_last_start = [0.0]
JST = timezone(timedelta(hours=9))


def get(url):
    for attempt in range(3):
        wait = MIN_INTERVAL - (time.time() - _last_start[0])
        if wait > 0:
            time.sleep(wait)
        _last_start[0] = time.time()
        try:
            r = requests.get(url, headers=HEADERS, timeout=180)
            if r.status_code == 200:
                return r
            print(f"  HTTP {r.status_code} attempt {attempt+1}: {url}", file=sys.stderr)
        except requests.RequestException as e:
            print(f"  error attempt {attempt+1}: {e}", file=sys.stderr)
    return None


def main():
    survey_years = [int(x) for x in sys.argv[1:]] or [2025, 2024]
    only_ids = set()
    if os.environ.get("LAYER15_ONLY_IDS"):
        only_ids = set(os.environ["LAYER15_ONLY_IDS"].split(","))
    os.makedirs(SRC_DIR, exist_ok=True)
    log = []
    if os.path.exists(LOG_PATH):
        log = json.load(open(LOG_PATH, encoding="utf-8"))
    done = {e["statInfId"] for e in log if e.get("status") == "ok"}
    for sy in survey_years:
        inv = json.load(open(os.path.join(ROOT, "layer15_work", f"inventory_{sy}.json"), encoding="utf-8"))
        fy = sy - 1
        for ds in inv["datasets"]:
            tno = (ds["table_no_raw"] or "").strip().zfill(2)
            if tno not in PRIORITY_TABLES:
                continue
            sid = ds["statInfId"]
            if only_ids and sid not in only_ids:
                continue
            if sid in done:
                print(f"skip (already fetched) {sid}")
                continue
            dl = next((d for d in ds["downloads"] if d["file_type"] == "EXCEL"), None)
            if dl is None:
                log.append({"statInfId": sid, "fiscal_year": fy, "status": "no_excel_format",
                            "table_name": ds["table_name"]})
                continue
            url = dl["url"]
            print(f"fetch FY{fy} table {tno} {ds['table_name']} {sid}")
            r = get(url)
            if r is None:
                log.append({"statInfId": sid, "fiscal_year": fy, "status": "fetch_failed",
                            "table_name": ds["table_name"], "url": url})
                continue
            cd = r.headers.get("Content-Disposition", "")
            m = re.search(r"filename\*=UTF-8''([^;]+)", cd)
            server_name = m.group(1) if m else None
            saved = f"FY{fy}_t{tno.zfill(2)}_{sid}.xlsx"
            path = os.path.join(SRC_DIR, saved)
            with open(path, "wb") as f:
                f.write(r.content)
            is_xlsx = r.content[:2] == b"PK"
            log.append({
                "statInfId": sid,
                "fiscal_year": fy,
                "survey_year": sy,
                "table_no": tno,
                "table_name": ds["table_name"],
                "published_or_updated_date": ds["published_or_updated_date"],
                "fetched_at_jst": datetime.now(JST).isoformat(timespec="seconds"),
                "url": url,
                "fileKind": dl["fileKind"],
                "file_id": dl["file_id"],
                "server_filename": server_name,
                "saved_filename": saved,
                "bytes": len(r.content),
                "sha256": hashlib.sha256(r.content).hexdigest(),
                "magic_ok_xlsx": is_xlsx,
                "status": "ok" if is_xlsx else "unexpected_content",
            })
            print(f"  -> {saved} {len(r.content)} bytes xlsx={is_xlsx}")
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                json.dump(log, f, ensure_ascii=False, indent=1)
    print("done")


if __name__ == "__main__":
    main()
