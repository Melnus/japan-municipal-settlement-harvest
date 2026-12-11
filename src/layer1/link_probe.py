#!/usr/bin/env python3
"""Link-only probe: fetch HTML pages (never data files) with per-host throttling.

Usage: python3 src/link_probe.py URL [URL ...]
Caches HTML under link_probe_cache/ and prints JSON lines:
{url, status, final_url, title, links:[{href,text,heading}], error}
Rate: per-host minimum 1.1s between request starts, sequential, retries <=2.
Refuses URLs whose path ends in a data-file extension, and aborts if the
response content-type is not HTML.
"""
import hashlib
import json
import os
import sys
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests

DATA_EXT = (".xlsx", ".xls", ".pdf", ".zip", ".csv", ".doc", ".docx", ".ppt", ".pptx")
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "link_probe_cache")
MIN_INTERVAL = 1.1
_last_start = {}


def throttle(host):
    now = time.monotonic()
    wait = _last_start.get(host, 0) + MIN_INTERVAL - now
    if wait > 0:
        time.sleep(wait)
    _last_start[host] = time.monotonic()


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.title = ""
        self._in_title = False
        self._heading_tag = None
        self._heading_buf = []
        self.current_heading = ""
        self._anchor = None

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag in ("h1", "h2", "h3", "h4", "h5"):
            self._heading_tag = tag
            self._heading_buf = []
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self._anchor = {"href": href, "text_buf": [], "heading": self.current_heading}

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif self._heading_tag == tag:
            text = " ".join("".join(self._heading_buf).split())
            if text:
                self.current_heading = text
            self._heading_tag = None
        elif tag == "a" and self._anchor is not None:
            text = " ".join("".join(self._anchor["text_buf"]).split())
            self.links.append({"href": self._anchor["href"], "text": text,
                               "heading": self._anchor["heading"]})
            self._anchor = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._heading_tag:
            self._heading_buf.append(data)
        if self._anchor is not None:
            self._anchor["text_buf"].append(data)


def fetch(url):
    path = urlparse(url).path.lower()
    if path.endswith(DATA_EXT):
        return {"url": url, "status": None, "error": "refused: data-file extension"}
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache_path = os.path.join(CACHE_DIR, hashlib.sha256(url.encode()).hexdigest()[:24] + ".html")
    meta_path = cache_path + ".json"
    if os.path.exists(cache_path) and os.path.exists(meta_path):
        meta = json.load(open(meta_path))
        html = open(cache_path, encoding="utf-8", errors="replace").read()
        meta["cached"] = True
    else:
        host = urlparse(url).netloc
        meta = {"url": url, "status": None, "final_url": None, "error": None}
        html = None
        for attempt in range(3):  # initial + max 2 retries
            throttle(host)
            try:
                r = requests.get(url, timeout=20, stream=True,
                                 headers={"User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"})
                meta["status"] = r.status_code
                meta["final_url"] = r.url
                ctype = r.headers.get("content-type", "")
                meta["content_type"] = ctype
                if "html" not in ctype.lower():
                    meta["error"] = f"aborted: non-HTML content-type {ctype!r}"
                    r.close()
                    break
                raw = r.content
                r.close()
                if r.status_code == 200:
                    enc = r.encoding
                    html = None
                    candidates = []
                    if enc and enc.lower() not in ("iso-8859-1",):
                        candidates.append(enc)
                    candidates += ["utf-8", "cp932"]
                    for cand in candidates:
                        try:
                            html = raw.decode(cand)
                            break
                        except (LookupError, UnicodeDecodeError):
                            continue
                    if html is None:
                        html = raw.decode("utf-8", errors="replace")
                    with open(cache_path, "w", encoding="utf-8") as f:
                        f.write(html)
                    with open(meta_path, "w", encoding="utf-8") as f:
                        json.dump(meta, f, ensure_ascii=False)
                break
            except requests.RequestException as e:
                meta["error"] = f"{type(e).__name__}: {e}"
                if attempt == 2:
                    break
        meta["cached"] = False
    result = dict(meta)
    result["title"] = ""
    result["links"] = []
    if html:
        p = LinkParser()
        try:
            p.feed(html)
        except Exception as e:
            result["parse_error"] = str(e)
        result["title"] = " ".join(p.title.split())
        base = result.get("final_url") or url
        for lnk in p.links:
            lnk["href"] = urljoin(base, lnk["href"])
        result["links"] = p.links
    return result


if __name__ == "__main__":
    for u in sys.argv[1:]:
        print(json.dumps(fetch(u), ensure_ascii=False))
