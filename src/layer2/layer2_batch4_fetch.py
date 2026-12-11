# -*- coding: utf-8 -*-
"""Layer-2 batch-4 (work C) source fetcher / resolver.

Targets: ranks 31-60 of the 135 "settlement book link" municipalities
(layer2_inventory.json), FY2024 expenditure descending, excluding the 30
already attempted in batch 1.

For HTML inventory URLs, the page (plus the inventory evidence page) is
scanned for PDF links; FY2024 general-account settlement-book candidates
(detail book preferred) are scored and downloaded. Direct PDF URLs are
downloaded as-is, and the evidence page is still scanned for sibling
volumes of split books. Rate discipline (same as batches 1-2): per-host
request-start interval >= 1.1 s, one connection at a time (strictly
sequential), at most 2 retries. Already-downloaded files are never
re-fetched. Outputs: layer2_batch4_work/registry.json (targets with
documents), fetch_log.json, fetch_results.json. The batch-1 registry is
never touched. Supplementary hand-resolved URLs can be supplied via
layer2_batch4_work/extra_docs.json = {slug: [url, ...]}.
By Melnus.
"""
import hashlib
import json
import os
import re
import sys
import time
from urllib.parse import urljoin, urlparse, unquote

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "vendor"))
import pdfplumber  # noqa: E402

BASE = os.path.join(os.path.dirname(__file__), "..")
WORK = os.path.join(BASE, "layer2_batch4_work")
os.makedirs(WORK, exist_ok=True)
REGISTRY = os.path.join(WORK, "registry.json")
LOG_PATH = os.path.join(WORK, "fetch_log.json")
RES_PATH = os.path.join(WORK, "fetch_results.json")
EXTRA = os.path.join(WORK, "extra_docs.json")
UA = {"User-Agent": "Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)"}

# rank, prefecture, municipality, code, slug, layer1 expenditure (thousand yen),
# inventory url, evidence page url
TARGETS = [
    (31, "東京都", "墨田区", "131075", "sumida", 146464279,
     "https://www.city.sumida.lg.jp/kuseijoho/gyoseikaikaku_zaisei/kaikei/kessansyo/r6kessan.html",
     "https://www.city.sumida.lg.jp/kuseijoho/gyoseikaikaku_zaisei/kaikei/kessansyo/index.html"),
    (32, "北海道", "函館市", "012025", "hakodate", 143481696,
     "https://joruri-cms.city.hakodate.hokkaido.jp/docs/2025082000029/file_contents/kessan-1-10kessansyo.pdf",
     None),
    (33, "大阪府", "高槻市", "272078", "takatsuki", 142756451,
     "https://www.city.takatsuki.osaka.jp/uploaded/attachment/59658.pdf",
     "https://www.city.takatsuki.osaka.jp/soshiki/78/4672.html"),
    (34, "東京都", "中央区", "131024", "chuo", 137272635,
     "https://www.city.chuo.lg.jp/a0047/kusei/zaisei/kessan/r6_kessansho.html",
     "https://www.city.chuo.lg.jp/a0047/kusei/zaisei/kessan/r6_kessansho.html"),
    (35, "青森県", "青森市", "022012", "aomori", 135601470,
     "https://www.city.aomori.aomori.jp/_res/projects/default_project/_page_/001/007/411/r6kessansyo.pdf",
     "https://www.city.aomori.aomori.jp/shisei/gyouzaiseiunei/1007411/index.html"),
    (36, "東京都", "文京区", "131059", "bunkyo", 135448272,
     "https://www.city.bunkyo.lg.jp/documents/5589/r6kessannsho.pdf",
     "https://www.city.bunkyo.lg.jp/b043/p005795.html"),
    (37, "岩手県", "盛岡市", "032018", "morioka", 132885629,
     "https://www.city.morioka.iwate.jp/shisei/zaisei/kessan/1054397/1054810.html",
     "https://www.city.morioka.iwate.jp/shisei/zaisei/kessan/1054397/index.html"),
    (38, "東京都", "府中市", "132063", "fuchu", 132861374,
     "https://www.city.fuchu.tokyo.jp/gyosei/zaise/kessan/kessansho/index.html",
     "https://www.city.fuchu.tokyo.jp/gyosei/zaise/kessan/index.html"),
    (39, "埼玉県", "越谷市", "112224", "koshigaya", 132297605,
     "https://www.city.koshigaya.saitama.jp/kurashi_shisei/shisei/yosankessan/kessan/jikobetumeisai/2025/koshigaya_contents_2025.html",
     "https://www.city.koshigaya.saitama.jp/kurashi_shisei/shisei/yosankessan/kessan/jikobetumeisai/index.html"),
    (40, "東京都", "目黒区", "131105", "meguro", 131964230,
     "https://www.city.meguro.tokyo.jp/documents/2232/06kessansyo.pdf",
     "https://www.city.meguro.tokyo.jp/kaikei/kusei/yosan/kessan.html"),
    (41, "福島県", "福島市", "072010", "fukushima", 131573365,
     "https://www.city.fukushima.fukushima.jp/material/files/group/70/R6kessansyo.pdf",
     "https://www.city.fukushima.fukushima.jp/shisei/gyozaisei/2/11119.html"),
    (42, "埼玉県", "所沢市", "112089", "tokorozawa", 130386256,
     "https://www.city.tokorozawa.saitama.jp/shiseijoho/layer1/sainyusaishutukesansho.html",
     "https://www.city.tokorozawa.saitama.jp/shiseijoho/layer1/sainyusaishutukesansho.html"),
    (43, "長崎県", "佐世保市", "422029", "sasebo", 129462218,
     "https://www.city.sasebo.lg.jp/documents/36661/wakariyasuikessansho05_1.pdf",
     "https://www.city.sasebo.lg.jp/zaimu/zaisei/wakariyasuikessansyo.html"),
    (44, "東京都", "渋谷区", "131130", "shibuya", 124537676,
     "https://files.city.shibuya.tokyo.jp/assets/12995aba8b194961be709ba879857f70/f872999810b9409f959ca0f30577b2a0/kessan06_kessansho06.pdf",
     "https://www.city.shibuya.tokyo.jp/kusei/zaisei/kessan-aramashi/kessan06.html"),
    (45, "大阪府", "八尾市", "272124", "yao", 124326820,
     "https://www.city.yao.osaka.jp/shisei/seisaku_keikaku_zaisei/1009738/1009743/1009746.html",
     "https://www.city.yao.osaka.jp/shisei/seisaku_keikaku_zaisei/1009738/1009743/index.html"),
    (46, "三重県", "津市", "242012", "tsu", 122921473,
     "https://www.info.city.tsu.mie.jp/_res/projects/default_project/_page_/001/005/578/6kessan.pdf",
     "https://www.info.city.tsu.mie.jp/shisei/zaisei/1005577/1005578.html"),
    (47, "東京都", "台東区", "131067", "taito", 121936650,
     "https://www.city.taito.lg.jp/kusei/zaisei/kessan/r6kessan.files/R6kessannsyo.pdf",
     "https://www.city.taito.lg.jp/kusei/zaisei/kessan/r6kessan.html"),
    (48, "千葉県", "市原市", "122190", "ichihara", 119499930,
     "https://www.city.ichihara.chiba.jp/article?articleId=68dde7d955bddc7f0412ba4a",
     "https://www.city.ichihara.chiba.jp/article?articleId=68dde7d955bddc7f0412ba4a"),
    (49, "兵庫県", "宝塚市", "282146", "takarazuka", 117398160,
     "https://www.city.takarazuka.hyogo.jp/1060687/1060727/1000137/1045643/1061305.html",
     "https://www.city.takarazuka.hyogo.jp/1060687/1060727/1000137/1045643/index.html"),
    (50, "茨城県", "つくば市", "082201", "tsukuba", 117173161,
     "http://www.city.tsukuba.lg.jp/material/files/group/147/6kessan01.pdf",
     "https://www.city.tsukuba.lg.jp/shisei/joho/zaisei/1002388.html"),
    (51, "鳥取県", "鳥取市", "312011", "tottori", 111350916,
     "https://www.city.tottori.lg.jp/uploaded/attachment/29402.pdf",
     "https://www.city.tottori.lg.jp/uploaded/attachment/29402.pdf"),
    (52, "山形県", "山形市", "062014", "yamagata", 111197489,
     "https://www.city.yamagata-yamagata.lg.jp/_res/projects/default_project/_page_/001/016/930/kessansyo-2024.pdf",
     "https://www.city.yamagata-yamagata.lg.jp/shiseijoho/zaisei/1013834/1016930.html"),
    (53, "静岡県", "富士市", "222101", "fuji", 110851910,
     "https://www.city.fuji.shizuoka.jp/documents/15276/01r6.pdf",
     "https://www.city.fuji.shizuoka.jp/1070000000/p007735.html"),
    (54, "山口県", "山口市", "352039", "yamaguchi", 107239725,
     "https://www.city.yamaguchi.lg.jp/site/shiseijoho/165930.html",
     "https://www.city.yamaguchi.lg.jp/site/shiseijoho/165930.html"),
    (55, "新潟県", "上越市", "152226", "joetsu", 106860468,
     "https://www.city.joetsu.niigata.jp/soshiki/zaisei/q-a-zaisei.html",
     "https://www.city.joetsu.niigata.jp/soshiki/zaisei/q-a-zaisei.html"),
    (56, "北海道", "釧路市", "012068", "kushiro", 105952748,
     "https://www.city.kushiro.lg.jp/_res/projects/default_project/_page_/001/017/205/r6kessansyo.pdf",
     "https://www.city.kushiro.lg.jp/shisei/zaisei/1007143/1017205.html"),
    (57, "北海道", "帯広市", "012076", "obihiro", 99842658,
     "https://www.city.obihiro.hokkaido.jp/shisei/yosan/kessan/1003561.html",
     "https://www.city.obihiro.hokkaido.jp/shisei/yosan/kessan/index.html"),
    (58, "兵庫県", "加古川市", "282103", "kakogawa", 99290953,
     "https://www.city.kakogawa.hyogo.jp/material/files/group/9/R6-sasshi3.pdf",
     "https://www.city.kakogawa.hyogo.jp/material/files/group/9/R6-sasshi3.pdf"),
    (59, "群馬県", "太田市", "102059", "ota", 96959956,
     "https://www.city.ota.gunma.jp/uploaded/attachment/34986.pdf",
     "https://www.city.ota.gunma.jp/page/1051972.html"),
    (60, "群馬県", "伊勢崎市", "102041", "isesaki", 93310351,
     "https://www.city.isesaki.gunma.jp/material/files/group/61/H29_kessansyo.pdf",
     "https://www.city.isesaki.gunma.jp/gyoseijoho/gyozaisei/zaisei_yosan_kessan/kessan/16407.html"),
]

_last_start = {}
LOG = {"requests": [], "pages": []}


def _pace(url):
    host = urlparse(url).netloc
    last = _last_start.get(host)
    if last is not None:
        wait = 1.1 - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    _last_start[host] = time.monotonic()


def paced_get_text(url, timeout=60):
    """Fetch an HTML page (paced, <=2 retries). Returns (text, final_url)."""
    err = None
    for attempt in range(3):
        _pace(url)
        try:
            r = requests.get(url, headers=UA, timeout=timeout)
            LOG["pages"].append({"url": url, "status": r.status_code, "attempts": attempt + 1})
            if r.status_code == 200:
                r.encoding = r.apparent_encoding or "utf-8"
                return r.text, r.url
            err = f"HTTP {r.status_code}"
            if r.status_code in (404, 410, 403):
                break
        except requests.RequestException as e:
            err = f"{type(e).__name__}: {e}"
            LOG["pages"].append({"url": url, "error": err})
        if attempt < 2:
            time.sleep(2.0)
    raise RuntimeError(err or "fetch failed")


def paced_download(url, dest, timeout=600):
    host = urlparse(url).netloc
    err = None
    for attempt in range(3):
        _pace(url)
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
                    LOG["requests"].append({"url": url, "file": dest, "status": 200,
                                            "attempts": attempt + 1, "bytes": n})
                    return n, attempt
                err = f"HTTP {r.status_code}"
                LOG["requests"].append({"url": url, "error": err})
                if r.status_code in (404, 410, 403):
                    break
        except requests.RequestException as e:
            err = f"{type(e).__name__}: {e}"
            LOG["requests"].append({"url": url, "error": err})
        if attempt < 2:
            time.sleep(2.0)
    raise RuntimeError(err or "fetch failed")


_A_RE = re.compile(r'<a\s[^>]*?href\s*=\s*"([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")


def extract_links(html_text, base_url):
    out = []
    for href, inner in _A_RE.findall(html_text):
        text = _TAG_RE.sub("", inner)
        text = re.sub(r"\s+", " ", text).strip()
        out.append((urljoin(base_url, href), text))
    return out


_YEAR_TXT = re.compile(r"令和\s*(\d{1,2})\s*年度")
_YEAR_URL = re.compile(r"(?:^|[^0-9])r(\d{1,2})(?:[^0-9]|$)")
_YEAR_URL2 = re.compile(r"(?:^|[^0-9])(\d{1,2})kessan")


def score_pdf(text, url):
    u = unquote(url).lower()
    t = text or ""
    s = 0
    # fiscal-year discrimination: FY2024 = Reiwa 6. A different explicit
    # year marker (Reiwa 5/7 text, r5/r7 filename) disqualifies the file.
    years = set()
    m = _YEAR_TXT.search(t)
    if m:
        years.add(int(m.group(1)))
    fn = u.rsplit("/", 1)[-1]
    for mm in _YEAR_URL.finditer(fn):
        years.add(int(mm.group(1)))
    m = re.search(r"\d{1,3}r(\d{1,2})(?=[^0-9]|$)", fn)  # fuji style: 03r7.pdf
    if m:
        years.add(int(m.group(1)))
    m = re.search(r"r(\d{1,2})kessan", fn)
    if m:
        years.add(int(m.group(1)))
    if years:
        if years == {6}:
            s += 3
        elif 6 not in years:
            s -= 20
    if "明細" in t or "meisai" in u or "jiko" in u:
        s += 4
    if "決算書" in t or "kessansyo" in u or "kessansho" in u or "kessannsyo" in u:
        s += 3
    if "決算" in t or "kessan" in u:
        s += 2
    if "令和6" in t or "r6" in u or "2024" in u or "06kessan" in u:
        s += 1
    if ("予算" in t and "決算" not in t) or ("yosan" in u and "kessan" not in u):
        s -= 6
    for bad in ("わかりやすい", "概要", "カード", "財務書類", "決算状況", "分析", "健全化"):
        if bad in t:
            s -= 5
    if "見込" in t:
        s -= 3
    if "h29" in u or "平成29" in t:
        s -= 20
    return s


def probe_pdf(path):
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


def resolve_target(slug, inv_url, ev_url):
    """Return (candidate_pdf_urls_in_order, notes)."""
    notes = []
    direct = []
    pages = []
    if inv_url and inv_url.lower().split("?")[0].endswith(".pdf"):
        if slug != "isesaki":  # isesaki inventory PDF is the H29 edition: skip
            direct.append(inv_url)
        else:
            notes.append("inventory PDF is FY2017 (H29) edition; skipped, R6 sought on evidence page")
    else:
        if inv_url:
            pages.append(inv_url)
    if ev_url and ev_url not in pages and not ev_url.lower().split("?")[0].endswith(".pdf"):
        pages.append(ev_url)
    found = []  # (score, order, url, text)
    order = 0
    scanned = []
    frontier = list(pages)
    for depth in range(2):
        next_frontier = []
        for purl in frontier:
            if purl in scanned:
                continue
            scanned.append(purl)
            try:
                html_text, final_url = paced_get_text(purl)
            except Exception as e:
                notes.append(f"page fetch failed {purl}: {e}")
                continue
            links = extract_links(html_text, final_url)
            for href, text in links:
                low = href.lower().split("?")[0]
                if low.endswith(".pdf"):
                    sc = score_pdf(text, href)
                    found.append((sc, order, href, text))
                    order += 1
                elif depth == 0 and ("決算" in text and "予算" not in text.replace("決算", "")) \
                        and urlparse(href).netloc == urlparse(final_url).netloc:
                    next_frontier.append(href)
        if any(f[0] >= 3 for f in found):
            break
        frontier = next_frontier[:4]
        if not frontier:
            break
    found.sort(key=lambda x: (-x[0], x[1]))
    selected = [f[2] for f in found if f[0] >= 3][:10]
    if not selected and found:
        selected = [f[2] for f in found if f[0] >= 1][:3]
        if selected:
            notes.append("no PDF scored >=3; took best low-score candidates: " +
                         "; ".join(f"{f[2]} (score {f[0]}, text '{f[3][:40]}')" for f in found if f[0] >= 1)[:400])
    notes.append("pdf candidates: " + "; ".join(f"{f[2]} [score {f[0]} '{f[3][:30]}']" for f in found[:20]))
    out = list(direct)
    for u in selected:
        if u not in out:
            out.append(u)
    return out[:12], notes


def main():
    only = set(sys.argv[1:])
    extra = {}
    if os.path.exists(EXTRA):
        extra = json.load(open(EXTRA, encoding="utf-8"))
    if os.path.exists(LOG_PATH):
        LOG.update(json.load(open(LOG_PATH, encoding="utf-8")))
    results = []
    if os.path.exists(RES_PATH):
        results = json.load(open(RES_PATH, encoding="utf-8"))
    reg = {"targets": []}
    if os.path.exists(REGISTRY):
        reg = json.load(open(REGISTRY, encoding="utf-8"))
    reg_by_slug = {t["slug"]: t for t in reg["targets"]}
    for (rank, pref, muni, code, slug, l1, inv_url, ev_url) in TARGETS:
        if only and slug not in only:
            if slug in reg_by_slug:
                reg["targets"] = [t for t in reg["targets"] if t["slug"] != slug] + [reg_by_slug[slug]]
            continue
        tgt = reg_by_slug.get(slug) or {
            "rank": rank, "prefecture": pref, "municipality": muni,
            "municipality_code": code, "slug": slug,
            "layer1_expenditure_thousand_yen": l1,
            "inventory_url": inv_url, "evidence_page_url": ev_url,
            "documents": []}
        have = {d["url"] for d in tgt["documents"]}
        urls, notes = resolve_target(slug, inv_url, ev_url)
        for u in extra.get(slug, []):
            if u not in urls:
                urls.append(u)
        tgt["resolution_notes"] = notes
        for url in urls:
            if url in have:
                continue
            fname = os.path.basename(urlparse(url).path) or "document.pdf"
            ddir = os.path.join(BASE, "sources_layer2", slug)
            os.makedirs(ddir, exist_ok=True)
            local = os.path.join(ddir, fname)
            rel = os.path.relpath(local, BASE)
            doc = {"url": url, "role": "detail", "local_file": rel}
            if os.path.exists(local) and os.path.getsize(local) > 0:
                status = "existing"
            else:
                try:
                    paced_download(url, local)
                    status = "downloaded"
                except Exception as e:
                    status = f"failed: {e}"
                    tgt.setdefault("fetch_errors", []).append({"url": url, "error": str(e)})
            rec = {"slug": slug, "municipality": muni, "url": url, "status": status,
                   "file": rel}
            if status in ("downloaded", "existing"):
                doc["bytes"] = os.path.getsize(local)
                doc["sha256"] = sha256_of(local)
                rec["bytes"] = doc["bytes"]
                rec["sha256"] = doc["sha256"]
                if local.lower().endswith(".pdf"):
                    try:
                        doc["probe"] = probe_pdf(local)
                        rec["probe"] = doc["probe"]
                    except Exception as e:
                        rec["probe_error"] = str(e)
                tgt["documents"].append(doc)
                have.add(url)
            results = [r for r in results if not (r["slug"] == slug and r["url"] == url)]
            results.append(rec)
            print(slug, status, url, rec.get("bytes"),
                  (rec.get("probe") or {}).get("pages"),
                  (rec.get("probe") or {}).get("text_layer"),
                  (rec.get("probe") or {}).get("detail_markers"), flush=True)
            json.dump(LOG, open(LOG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            json.dump(results, open(RES_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        reg["targets"] = [t for t in reg["targets"] if t["slug"] != slug] + [tgt]
        reg["targets"].sort(key=lambda t: t["rank"])
        json.dump(reg, open(REGISTRY, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
        print(slug, "docs:", len(tgt["documents"]), flush=True)


if __name__ == "__main__":
    main()
