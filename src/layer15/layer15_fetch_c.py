#!/usr/bin/env python3
"""Layer 1.5 (agent C): download the NON-priority e-Stat datasets
(地方財政状況調査 個別データ 市町村分, survey years 2021-2025)
into sources_layer15/ and log every fetch to layer15_work/fetch_log_c.json.

Priority tables handled by agents A/B and EXCLUDED here (main editions only):
  02 決算収支の状況, 04 歳入内訳, 05 収入の状況,
  07-11 歳出内訳及び財源内訳（その１～その５）, 14 性質別経費の状況.
復旧・復興事業分 (tables 43,44,46,74-80) and 全国防災事業分 (88,91,92,81-87)
are separate table numbers and ARE stored here.

Rate rules: >=1.1s between request starts, single connection, max 2 retries.
Resumable: datasets already logged ok and present on disk are skipped.
"""
import json
import re
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
WORK = BASE_DIR / "layer15_work"
SRC = BASE_DIR / "sources_layer15"
SRC.mkdir(exist_ok=True)
LOG_PATH = WORK / "fetch_log_c.json"
DL_URL = "https://www.e-stat.go.jp/stat-search/file-download?statInfId={sid}&fileKind={kind}"
UA = {"User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"}
INTERVAL = 1.15
JST = timezone(timedelta(hours=9))

_last = [0.0]


def clean_title(t):
    return t.split("※")[0].strip()


def note_of(t):
    parts = t.split("※", 1)
    return ("※" + parts[1].strip()) if len(parts) > 1 else ""


SONO = {"その１": 1, "その２": 2, "その３": 3, "その４": 4, "その５": 5,
        "その６": 6, "その７": 7}


def classify(records):
    """Return list of dicts with priority flag. Tracks 〃 series context."""
    out = []
    series = None  # 'main' | 'fukkyu' | 'bousai'
    for r in records:
        t = clean_title(r["title"])
        prio = False
        if "歳出内訳及び財源内訳" in t:
            if t.startswith("復旧・復興"):
                series = "fukkyu"
            elif t.startswith("全国防災"):
                series = "bousai"
            else:
                series = "main"
            sono = next((v for k, v in SONO.items() if k in t), None)
            if series == "main" and sono is not None and sono <= 7:
                prio = True
        elif t.startswith("〃") and any(k in t for k in SONO):
            sono = next((v for k, v in SONO.items() if k in t), None)
            if series == "main" and sono is not None and sono <= 7:
                prio = True
        # NOTE: A/B's actual scope (confirmed from fetch_log_a/b.json on disk)
        # is tables 02,04,05,07-14,20 -- i.e. it also covers 12/13
        # (歳出内訳その６・その７) and 20 (維持補修費及び受託事業費の
        # 目的別の状況 = 目的別単独表). Excluded here accordingly.
        if t in ("決算収支の状況", "歳入内訳", "収入の状況_1", "収入の状況_2",
                 "性質別経費の状況_1", "性質別経費の状況_2",
                 "維持補修費及び受託事業費の目的別の状況_1",
                 "維持補修費及び受託事業費の目的別の状況_2",
                 "維持補修費及び受託事業費の目的別の状況_3"):
            prio = True
        out.append({"title": t, "note": note_of(r["title"]),
                    "updated": r["updated"], "files": r["files"],
                    "priority_ab": prio})
    # Second pass: datasets re-sorted to the top of the listing because of a
    # later file replacement lose their series context (e.g. survey 2024
    # main-series その５_2, statInfId ...605 right after その５_1 ...604).
    # A 〃（そのN)_2 whose statInfId is exactly +1 of a main-series （そのN)_1
    # is the main-series part 2.
    main_part1 = {}
    for o in out:
        if o["priority_ab"] and o["title"].endswith("_1"):
            sono = next((v for k, v in SONO.items() if k in o["title"]), None)
            if sono is not None and "歳出内訳" in o["title"] or (
                    sono is not None and o["title"].startswith("〃")):
                sid = o["files"].get("0", {}).get("statInfId")
                if sid:
                    main_part1[int(sid)] = sono
    for o in out:
        if not o["priority_ab"] and o["title"].startswith("〃"):
            sono = next((v for k, v in SONO.items() if k in o["title"]), None)
            sid = o["files"].get("0", {}).get("statInfId")
            if sono is not None and sono <= 7 and sid and \
                    main_part1.get(int(sid) - 1) == sono:
                o["priority_ab"] = True
    return out


def parse_server_name(cd):
    if not cd:
        return ""
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd)
    if m:
        return urllib.parse.unquote(m.group(1))
    m = re.search(r'filename="?([^";]+)"?', cd)
    return m.group(1) if m else ""


def table_from_server_name(name):
    """a0010202461140100.xlsx -> (14, '01'); returns (None, None) if no match."""
    m = re.match(r"a0010202\d{3}(\d{2})(\d{2})00\.xlsx$", name or "")
    if m:
        return int(m.group(1)), m.group(2)
    return None, None


def sanitize(s):
    s = re.sub(r"[\s　]+", "", s)
    s = s.replace("/", "／").replace("〃", "同上")
    return s[:40]


def main():
    catalog = json.loads((WORK / "catalog_all.json").read_text(encoding="utf-8"))
    log = []
    if LOG_PATH.exists():
        log = json.loads(LOG_PATH.read_text(encoding="utf-8"))
    done = {e["statInfId"] for e in log if e.get("status") == "ok"
            and (SRC / e["stored_name"]).exists()}

    session = requests.Session()
    session.headers.update(UA)

    def fetch(url):
        for attempt in range(3):
            wait = INTERVAL - (time.time() - _last[0])
            if wait > 0:
                time.sleep(wait)
            try:
                r = session.get(url, timeout=180)
                _last[0] = time.time()
                if r.status_code == 200 and len(r.content) > 100:
                    return r, None
                err = f"HTTP {r.status_code} len={len(r.content)}"
            except requests.RequestException as e:
                _last[0] = time.time()
                err = f"{type(e).__name__}: {e}"
            print(f"    retry {attempt+1}: {err}", flush=True)
            time.sleep(2.0)
        return None, err

    total_ok = total_fail = total_skip = 0
    for year in sorted(catalog, key=int):
        records = classify(catalog[year])
        for rec in records:
            if rec["priority_ab"]:
                continue
            kind = "0" if "0" in rec["files"] else sorted(rec["files"])[0]
            sid = rec["files"][kind]["statInfId"]
            if sid in done:
                total_skip += 1
                continue
            r, err = fetch(DL_URL.format(sid=sid, kind=kind))
            entry = {
                "survey_year": int(year),
                "fiscal_year": int(year) - 1,
                "title": rec["title"],
                "note": rec["note"],
                "updated": rec["updated"],
                "statInfId": sid,
                "fileKind": kind,
                "fetched_at": datetime.now(JST).isoformat(timespec="seconds"),
            }
            if r is None:
                entry.update({"status": "failed", "error": err})
                total_fail += 1
                print(f"[{year}] FAIL {rec['title']} sid={sid}: {err}", flush=True)
            else:
                server_name = parse_server_name(r.headers.get("Content-Disposition", ""))
                entry["server_filename"] = server_name
                table, part = table_from_server_name(server_name)
                entry["table_no"] = table
                entry["part"] = part
                fmt = {"0": "EXCEL", "1": "CSV", "2": "PDF"}.get(kind, kind)
                entry["format"] = fmt
                ext = ".xlsx" if kind == "0" else (".pdf" if kind == "2" else ".csv")
                magic_ok = (r.content[:4] == b"PK\x03\x04") if kind == "0" else \
                           (r.content[:4] == b"%PDF") if kind == "2" else True
                entry["magic_ok"] = magic_ok
                if table is not None:
                    tag = f"t{table:02d}-{part}"
                elif "調査表様式" in rec["title"]:
                    tag = "form"
                elif rec["title"] == "作成要領":
                    tag = "guide"
                elif "集計表" in rec["title"]:
                    tag = "ref"
                else:
                    tag = "misc"
                stored = f"survey{year}_{tag}_{sanitize(rec['title'])}_{sid}{ext}"
                (SRC / stored).write_bytes(r.content)
                entry["stored_name"] = stored
                entry["bytes"] = len(r.content)
                entry["status"] = "ok" if magic_ok else "bad_magic"
                if magic_ok:
                    total_ok += 1
                else:
                    total_fail += 1
                print(f"[{year}] ok {stored} ({len(r.content)}B) table={table}", flush=True)
            log.append(entry)
            LOG_PATH.write_text(json.dumps(log, ensure_ascii=False, indent=1),
                                encoding="utf-8")
    print(f"DONE ok={total_ok} fail={total_fail} skipped={total_skip}", flush=True)


if __name__ == "__main__":
    main()
