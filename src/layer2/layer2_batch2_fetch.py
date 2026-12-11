# -*- coding: utf-8 -*-
"""Layer-2 batch-2 (task1) source fetcher.

Downloads the documents listed in layer2_batch2_work/task1_registry.json
into sources_layer2/<slug>/ and probes each PDF for a usable text layer.
Follows src/layer2_batch1_fetch.py conventions (paced_get / probe_pdf).
Rate discipline: per-host request-start interval >= 1.1 s, one connection
at a time (strictly sequential), at most 2 retries. Files already
downloaded are never re-fetched. Downloads are streamed to disk so large
PDFs (e.g. a ~72 MB detail book) do not sit whole in memory.
The batch-1 registry (layer2_batch1_sources.json) is never touched;
fetch metadata is written back only into the batch-2 work copy.
By Melnus.
"""
import hashlib
import json
import os
import sys
import time
from urllib.parse import urlparse

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "vendor"))
import pdfplumber  # noqa: E402

BASE = os.path.join(os.path.dirname(__file__), "..")
REGISTRY = os.path.join(BASE, "layer2_batch2_work", "task1_registry.json")
WORK = os.path.join(BASE, "layer2_batch2_work")
os.makedirs(WORK, exist_ok=True)
LOG_PATH = os.path.join(WORK, "fetch_log.json")
UA = {"User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"}

_last_start = {}


def paced_download(url, dest, timeout=300):
    """Stream-download url to dest with pacing + <=2 retries.
    Returns (bytes_written, attempts_used)."""
    host = urlparse(url).netloc
    last = _last_start.get(host)
    if last is not None:
        wait = 1.1 - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    err = None
    for attempt in range(3):  # initial + max 2 retries
        _last_start[host] = time.monotonic()
        try:
            with requests.get(url, headers=UA, timeout=timeout, stream=True) as r:
                if r.status_code == 200:
                    tmp = dest + ".part"
                    n = 0
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1 << 20):
                            if chunk:
                                f.write(chunk)
                                n += len(chunk)
                    os.replace(tmp, dest)
                    return n, attempt
                err = f"HTTP {r.status_code}"
                if r.status_code in (404, 410, 403):
                    break
        except requests.RequestException as e:
            err = f"{type(e).__name__}: {e}"
        if attempt < 2:
            time.sleep(2.0)
    raise RuntimeError(err or "fetch failed")


def probe_pdf(path):
    """Same sampled probe as batch-1 (at most 60 evenly spaced pages)."""
    out = {"pages": 0, "sampled_pages": 0, "sampled_pages_with_text": 0,
           "sampled_text_chars": 0, "detail_markers": 0,
           "first_page_text_sample": ""}
    with pdfplumber.open(path) as pdf:
        n = len(pdf.pages)
        out["pages"] = n
        if n <= 60:
            idx = list(range(n))
        else:
            step = n / 60.0
            idx = sorted({int(i * step) for i in range(60)})
        for i in idx:
            page = pdf.pages[i]
            t = page.extract_text() or ""
            out["sampled_pages"] += 1
            out["sampled_text_chars"] += len(t)
            if len(t.strip()) >= 20:
                out["sampled_pages_with_text"] += 1
            out["detail_markers"] += t.count("事項別明細書")
            if i == 0:
                out["first_page_text_sample"] = t[:200]
            page.close()
    sp = out["sampled_pages"] or 1
    out["text_layer"] = bool(out["pages"] and out["sampled_pages_with_text"] >= sp * 0.5
                             and out["sampled_text_chars"] >= sp * 20)
    return out


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    only = set(sys.argv[1:])  # optional slug filter
    reg = json.load(open(REGISTRY, encoding="utf-8"))
    log = {"requests": []}
    if os.path.exists(LOG_PATH):
        log = json.load(open(LOG_PATH, encoding="utf-8"))
    results = []
    res_path = os.path.join(WORK, "fetch_results.json")
    if os.path.exists(res_path):
        results = json.load(open(res_path, encoding="utf-8"))
    done_keys = {(r["slug"], r["url"]) for r in results}
    for tgt in reg["targets"]:
        slug = tgt["slug"]
        if only and slug not in only:
            continue
        for doc in tgt.get("documents", []):
            url = doc["url"]
            fname = os.path.basename(urlparse(url).path) or "document.bin"
            ddir = os.path.join(BASE, "sources_layer2", slug)
            os.makedirs(ddir, exist_ok=True)
            local = os.path.join(ddir, fname)
            rel = os.path.relpath(local, BASE)
            doc["local_file"] = rel
            if os.path.exists(local) and os.path.getsize(local) > 0:
                status = "existing"
            else:
                try:
                    nbytes, attempts = paced_download(url, local)
                    status = "downloaded"
                    log["requests"].append({"url": url, "file": rel, "status": 200,
                                            "attempts": attempts + 1, "bytes": nbytes})
                except Exception as e:  # recorded, never hidden
                    status = f"failed: {e}"
                    log["requests"].append({"url": url, "file": rel, "error": str(e)})
                    if (slug, url) not in done_keys:
                        results.append({"slug": slug, "municipality": tgt["municipality"],
                                        "url": url, "status": status})
                        done_keys.add((slug, url))
                    json.dump(log, open(LOG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                    json.dump(results, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                    json.dump(reg, open(REGISTRY, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
                    continue
            rec = {"slug": slug, "municipality": tgt["municipality"], "url": url,
                   "status": status, "file": doc["local_file"],
                   "bytes": os.path.getsize(local)}
            rec["sha256"] = sha256_of(local)
            doc["sha256"] = rec["sha256"]
            doc["bytes"] = rec["bytes"]
            if local.lower().endswith(".pdf"):
                try:
                    rec["probe"] = probe_pdf(local)
                    doc["probe"] = rec["probe"]
                except Exception as e:
                    rec["probe_error"] = str(e)
            results = [r for r in results if not (r["slug"] == slug and r["url"] == url)]
            results.append(rec)
            print(slug, status, rec["bytes"], rec.get("probe", {}).get("pages"),
                  rec.get("probe", {}).get("text_layer"), flush=True)
            json.dump(log, open(LOG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            json.dump(results, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            json.dump(reg, open(REGISTRY, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
