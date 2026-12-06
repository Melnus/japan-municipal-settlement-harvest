# -*- coding: utf-8 -*-
"""Layer-2 batch-4 (work D) driver: OCR track for the 7 municipalities
whose detail tables are scans / glyph-broken (adachi, itabashi, suginami,
setagaya, koto, kawaguchi, akita).

Pipeline per page: pdftoppm (PNG, configurable dpi) -> tesseract jpn TSV
(word + bounding box) -> words converted to PDF points (x * 72/dpi) in
exactly the dict format src/layer2_general.py consumes
({x0, y0, x1, y1, text}, same as G.extract_pages output). After that the
stock flow runs unchanged: segmentation (batch-1 segment_general, with
the batch-2 segment_virtual as fallback), G.calibrate, G.analyze_rows,
G.parse_single, G.shape, G.validate.

OCR token hygiene (deterministic reassembly only; no numeric fitting):
  - full-width digits / commas / periods folded to half-width;
  - a leading dash-like glyph (ー ― −) directly before digits folded to
    '-' (the printed minus sign is OCR'd as ー on some fonts);
  - amount fragments split by tesseract at the printed comma+space
    ('3,' '965,' '101,' '556') are re-merged into one token when they sit
    on the same line with a small x gap; the merged right edge is kept,
    so column calibration is unaffected.

Outputs are written only when BOTH kinds validate exactly (section ->
subsection -> item -> line rollup equals the printed totals to the yen,
zero mismatches) -- the same rule as batches 1-3. OCR words / text /
page images are cached under layer2_batch4_work/ocr/<slug>/ and never
mixed into layer2/ unless a municipality is confirmed.
By Melnus.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import layer2_general as G  # noqa: E402
import layer2_batch1_run as B1  # noqa: E402
import layer2_batch2_task2_run as T2  # noqa: E402

BASE = os.path.join(os.path.dirname(__file__), "..")
WORK4 = os.path.join(BASE, "layer2_batch4_work")
OCR_ROOT = os.path.join(WORK4, "ocr")
os.makedirs(OCR_ROOT, exist_ok=True)
REG = json.load(open(os.path.join(BASE, "layer2_batch1_sources.json"), encoding="utf-8"))
TARGETS = {t["slug"]: t for t in REG["targets"]}

_FW = str.maketrans("０１２３４５６７８９，．", "0123456789,.")
_DASH_LEAD = re.compile(r"^[ー―−–](?=[0-9])")


def normalize_text(t):
    t = t.translate(_FW).replace(" ", "").replace("　", "")
    t = _DASH_LEAD.sub("-", t)
    if t.startswith("△"):
        t = "-" + t[1:] if len(t) > 1 and t[1].isdigit() else t
    return t


def tsv_words(tsv_text, dpi):
    """Parse tesseract TSV into G-format word dicts (PDF points)."""
    scale = 72.0 / dpi
    words = []
    lines = tsv_text.splitlines()
    if not lines:
        return words
    hdr = lines[0].split("\t")
    idx = {name: i for i, name in enumerate(hdr)}
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) < len(hdr):
            continue
        try:
            if int(parts[idx["level"]]) != 5:
                continue
            left = float(parts[idx["left"]]); top = float(parts[idx["top"]])
            width = float(parts[idx["width"]]); height = float(parts[idx["height"]])
            conf = float(parts[idx["conf"]])
        except (ValueError, KeyError):
            continue
        text = normalize_text(parts[idx["text"]].strip())
        if not text or conf < 0:
            continue
        words.append({"x0": left * scale, "y0": top * scale,
                      "x1": (left + width) * scale, "y1": (top + height) * scale,
                      "text": text, "conf": conf})
    return words


_FRAG_HEAD = re.compile(r"^-?[0-9]{1,3},$|^-$")
_FRAG_TAIL = re.compile(r"^[0-9]{3},?$|^[0-9]{3}$")


def merge_amount_fragments(pages):
    """Re-merge amount tokens tesseract split at comma+space boundaries.
    Same-line fragments only; the first fragment must end with ',' (or be
    a bare '-') and each following fragment must be exactly 3 digits with
    an optional trailing comma; x gap must be <= 14 pt. A comma-less
    1-3 digit head followed by a 3-digit tail with gap <= 5 pt (comma
    misread as nothing) is merged as well."""
    out = []
    for words in pages:
        merged = []
        for ws in G.lines_of(words):
            cur = None
            for w in ws:
                t = w["text"]
                if cur is not None:
                    gap = w["x0"] - cur["x1"]
                    head_ok = cur["text"].endswith(",") or cur["text"] == "-"
                    comma_less_ok = (re.fullmatch(r"-?[0-9]{1,3}", cur["text"])
                                     and gap <= 5.0 and len(cur["text"].lstrip("-")) >= 1
                                     and "," in cur.get("_merged", ""))
                    if (head_ok or comma_less_ok) and _FRAG_TAIL.match(t) and gap <= 14.0:
                        cur = {**cur, "x1": w["x1"],
                               "text": cur["text"] + t,
                               "_merged": cur.get("_merged", cur["text"]) + ","}
                        continue
                    merged.append({k: v for k, v in cur.items() if k != "_merged"})
                    cur = None
                if _FRAG_HEAD.match(t) or re.fullmatch(r"-?[0-9]{1,3}", t):
                    cur = dict(w)
                else:
                    merged.append(w)
            if cur is not None:
                merged.append({k: v for k, v in cur.items() if k != "_merged"})
        out.append(merged)
    return out


def ocr_pdf_pages(pdf_path, slug, filebase, page_numbers, dpi=200, psm=3, lang="jpn"):
    """OCR the given 1-based pages of pdf_path. Returns (pages_by_no, stats).
    Results are cached as JSON + plain text + PNG under OCR_ROOT/<slug>/<filebase>/."""
    cache_dir = os.path.join(OCR_ROOT, slug, filebase)
    os.makedirs(cache_dir, exist_ok=True)
    pages = {}
    n_cached = n_run = 0
    for pno in page_numbers:
        jpath = os.path.join(cache_dir, f"p{pno:04d}.json")
        if os.path.exists(jpath):
            pages[pno] = json.load(open(jpath, encoding="utf-8"))
            n_cached += 1
            continue
        prefix = os.path.join(cache_dir, f"p{pno:04d}")
        subprocess.run(["/usr/bin/pdftoppm", "-f", str(pno), "-l", str(pno),
                        "-r", str(dpi), "-png", pdf_path, prefix],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pngs = [f for f in os.listdir(cache_dir)
                if f.startswith(f"p{pno:04d}-") and f.endswith(".png")]
        if not pngs:
            pages[pno] = []
            continue
        png = os.path.join(cache_dir, sorted(pngs)[0])
        r = subprocess.run(["/usr/bin/tesseract", png, "stdout", "-l", lang,
                            "--psm", str(psm), "tsv"],
                           capture_output=True, text=True)
        words = tsv_words(r.stdout, dpi)
        words = [{k: v for k, v in w.items() if k != "conf"} for w in words]
        json.dump(words, open(jpath, "w", encoding="utf-8"), ensure_ascii=False)
        txt = "\n".join(G.line_text(ws) for ws in G.lines_of(words))
        open(os.path.join(cache_dir, f"p{pno:04d}.txt"), "w", encoding="utf-8").write(txt)
        pages[pno] = words
        n_run += 1
    return pages, {"cached": n_cached, "ocr_run": n_run}


def build_pages(slug, file_specs, dpi=200, psm=3):
    """file_specs: [{local_file, url, role, pages: [1-based...]}].
    Returns (all_pages in document order, src_docs, page_map) where
    page_map[i] = (filebase, original 1-based page number)."""
    all_pages, src_docs, page_map = [], [], []
    for spec in file_specs:
        path = os.path.join(BASE, spec["local_file"])
        filebase = os.path.splitext(os.path.basename(spec["local_file"]))[0]
        pages_by_no, _stats = ocr_pdf_pages(path, slug, filebase, spec["pages"],
                                            dpi=dpi, psm=psm)
        for pno in spec["pages"]:
            words = G.clean_words([pages_by_no.get(pno, [])])[0]
            all_pages.append(words)
            page_map.append((filebase, pno))
        src_docs.append({"url": spec["url"], "file": spec["local_file"],
                         "role": spec["role"], "pages": len(spec["pages"]),
                         "ocr_pages_pdf": [spec["pages"][0], spec["pages"][-1]] if spec["pages"] else []})
    all_pages = merge_amount_fragments(all_pages)
    return all_pages, src_docs, page_map


def run_kinds(slug, tgt, all_pages, seg, seg_name):
    result = {"slug": slug, "municipality": tgt["municipality"],
              "segmentation": seg_name,
              "segment_pages": {k: [i + 1 for i in v] for k, v in seg.items()},
              "kinds": {}}
    rec_kans, printed = {}, {}
    for kind in ("rev", "exp"):
        idxs = seg[kind]
        if not idxs:
            result["kinds"][kind] = {"error": "no general-account detail pages detected"}
            continue
        cal, centers = G.calibrate(all_pages, idxs, kind)
        G.analyze_rows(all_pages, idxs, kind, cal)
        probs = []
        kans, grand = G.parse_single(all_pages, idxs, kind, cal, probs)
        shaped = G.shape(kans, kind)
        val = G.validate(kans, kind, grand)
        result["kinds"][kind] = {
            "pages": [idxs[0] + 1, idxs[-1] + 1], "page_count": len(idxs),
            "calibration": {
                "amount_cluster_right_edges": [round(c, 1) for c in cal.amount_clusters],
                "roles": cal.roles,
                "header_centers": {k: round(v, 1) for k, v in centers.items()},
                "depth_bands": [round(b, 1) for b in cal.depth_bands],
                "setsu_no_band": list(cal.setsu_no_band) if cal.setsu_no_band else None},
            "validation": {"ok": val["ok"], "stats": val["stats"],
                           "setsu_total_yen": val["setsu_total_yen"],
                           "setsu_coverage_pct": val["setsu_coverage_pct"],
                           "grand": val["grand"],
                           "mismatch_count": len(val["mismatches"]),
                           "mismatches_sample": val["mismatches"][:20]},
            "problems": len(probs), "problems_sample": probs[:20]}
        rec_kans[kind] = (shaped, kans, probs, val)
        printed[kind] = grand
    result["ok"] = all(result["kinds"].get(k, {}).get("validation", {}).get("ok")
                       for k in ("rev", "exp"))
    return result, rec_kans, printed


def write_outputs_ocr(slug, tgt, file_specs, src_docs, rec_kans, printed, method, all_pages, seg):
    """Kashiwa-format outputs (same shape as T2.write_outputs) plus the
    preserved OCR text of the detail pages under layer2/text/."""
    rec = {
        "municipality": tgt["municipality"], "municipality_code": tgt["municipality_code"],
        "prefecture": tgt["prefecture"], "fiscal_year": 2024,
        "account": "一般会計", "unit": "yen",
        "source": {"document": "令和6年度歳入歳出決算書（歳入歳出決算事項別明細書）",
                   "documents": src_docs, "extraction_method": method},
        "expenditure": rec_kans["exp"][0], "revenue": rec_kans["rev"][0],
        "printed_totals": {"expenditure_grand_total_yen": printed.get("exp"),
                           "revenue_grand_total_yen": printed.get("rev")},
        "parse_problems": {"expenditure": rec_kans["exp"][2], "revenue": rec_kans["rev"][2]},
    }
    outp = os.path.join(BASE, "layer2", f"FY2024-layer2_{slug}.json")
    json.dump(rec, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    val_out = {"internal_qa": {}, "coverage": {}}
    for kind, key in (("exp", "expenditure"), ("rev", "revenue")):
        kv = rec_kans[kind][3]
        val_out["internal_qa"][key] = {"ok": kv["ok"], "stats": kv["stats"],
                                       "mismatch_count": len(kv["mismatches"]),
                                       "mismatches_sample": kv["mismatches"][:20],
                                       "grand": kv["grand"]}
        val_out["coverage"][key] = {"setsu_total_yen": kv["setsu_total_yen"],
                                    "setsu_coverage_pct": kv["setsu_coverage_pct"]}
    val_out["layer1_reference"] = {
        "layer1_ordinary_account_expenditure_thousand_yen": tgt["layer1_expenditure_thousand_yen"],
        "note": "第1層は普通会計、第2層は一般会計。基盤差があるため一致は期待しない（参考値）。"}
    json.dump(val_out, open(os.path.join(BASE, "layer2", f"FY2024-layer2_{slug}_validation.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    txt_dir = os.path.join(BASE, "layer2", "text")
    os.makedirs(txt_dir, exist_ok=True)
    used = sorted(set(seg["rev"]) | set(seg["exp"]))
    for spec in file_specs:
        filebase = os.path.splitext(os.path.basename(spec["local_file"]))[0]
        dst = os.path.join(txt_dir, f"FY2024_{slug}_{os.path.basename(spec['local_file'])}.txt")
        if not os.path.exists(dst):
            cache_dir = os.path.join(OCR_ROOT, slug, filebase)
            chunks = []
            for pno in spec["pages"]:
                tp = os.path.join(cache_dir, f"p{pno:04d}.txt")
                if os.path.exists(tp):
                    chunks.append(f"===== p{pno} =====\n" + open(tp, encoding="utf-8").read())
            open(dst, "w", encoding="utf-8").write("\n".join(chunks))
    return outp


def run_job(job):
    slug = job["slug"]
    tgt = TARGETS[slug]
    dpi = job.get("dpi", 200)
    psm = job.get("psm", 3)
    file_specs = job["files"]
    all_pages, src_docs, page_map = build_pages(slug, file_specs, dpi=dpi, psm=psm)
    method = (f"OCR track (batch 4): pdftoppm {dpi}dpi PNG -> tesseract jpn "
              f"(--psm {psm}) TSV word boxes converted to PDF points (72/{dpi}); "
              "comma-fragment reassembly; generalized adapter src/layer2_general.py "
              "(calibrate/analyze_rows/parse_single/validate), driver "
              "src/layer2_batch4_ocr_run.py")
    if job.get("mode") == "spread":
        result, rec_kans, printed, seg = run_spread(slug, tgt, all_pages)
        result["mode"] = "spread"
    elif job.get("mode") == "merge_y":
        result, rec_kans, printed, seg = run_merge_y(slug, tgt, all_pages,
                                                     shift=job.get("shift", 700.0))
        result["mode"] = "merge_y"
    else:
        seg = B1.segment_general(all_pages)
        seg_name = "batch1_segment_general"
        if not seg["rev"] and not seg["exp"]:
            seg = T2.segment_virtual(all_pages)
            seg_name = "batch2_segment_virtual"
        result, rec_kans, printed = run_kinds(slug, tgt, all_pages, seg, seg_name)
        result["mode"] = "single"
    result["dpi"] = dpi
    result["psm"] = psm
    result["total_pages_ocrd"] = len(all_pages)
    result["page_map"] = [list(x) for x in page_map]
    if result["ok"]:
        outp = write_outputs_ocr(slug, tgt, file_specs, src_docs, rec_kans, printed,
                                 method, all_pages, seg)
        result["outputs"] = [os.path.relpath(outp, BASE)]
    out = os.path.join(WORK4, "d_run_results.json")
    prev = []
    if os.path.exists(out):
        prev = json.load(open(out, encoding="utf-8"))
    prev = [p for p in prev if p["slug"] != slug] + [result]
    json.dump(prev, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return result


def run_merge_y(slug, tgt, all_pages, shift=700.0):
    """merge_y spread variant on OCR pages (setagaya / koto pattern):
    left page = hierarchy + setsu + budget columns, right page = settled
    columns only, sharing y coordinates. The pair is merged into one wide
    virtual page (right side shifted by `shift`) and fed to the standard
    single-page parser. Mirrors layer2_batch2_task2_run.run_merge_y."""
    start, end = T2.general_range(all_pages)
    if start is None:
        start, end = 0, len(all_pages)
    ranged = all_pages[start:end]
    merged = []
    j = 0
    idxs = list(range(len(ranged)))
    while j < len(idxs):
        nxt_is_right = j + 1 < len(idxs) and not T2._is_left_page(ranged[idxs[j + 1]]) \
            and T2._has_settled_header(ranged[idxs[j + 1]])
        if j + 1 < len(idxs) and (T2._is_left_page(ranged[idxs[j]]) or nxt_is_right) \
                and not T2._is_left_page(ranged[idxs[j + 1]]):
            li, ri = idxs[j], idxs[j + 1]
            merged.append(list(ranged[li]) + [{**w, "x0": w["x0"] + shift, "x1": w["x1"] + shift}
                                              for w in ranged[ri]])
            j += 2
        else:
            j += 1
    seg = T2.segment_virtual(merged, lo=0, hi=len(merged))
    result, rec_kans, printed = run_kinds(slug, tgt, merged, seg, "segment_virtual_on_merged")
    result["general_range_original_pages"] = [start + 1, end]
    result["merged_page_count"] = len(merged)
    return result, rec_kans, printed, seg


def run_spread(slug, tgt, all_pages):
    """Spread layout on OCR pages: left page = hierarchy + budget columns,
    right page = setsu + settled columns, alternating. Mirrors
    layer2_batch1_run.run_spread's segmentation; general-account range is
    taken from account title pages when present, else the whole input."""
    def norm(s):
        return re.sub(r"\s+", "", s)
    start = None
    end = len(all_pages)
    for i, p in enumerate(all_pages):
        head = norm("".join(G.line_text(l) for l in G.lines_of(p)[:14]))
        if "歳入歳出決算事項別明細書" in head or "歳入歳出決算事項別明細書" in head:
            if "一般会計" in head and start is None:
                start = i
            elif start is not None and ("特別会計" in head or "事業会計" in head):
                end = i
                break
    if start is None:
        start = 0
    seqs = {"rev": [], "exp": []}
    kind = None
    for i in range(start, end):
        lines = G.lines_of(all_pages[i])
        alltxt = norm("".join(G.line_text(l) for l in lines))
        head = norm("".join(G.line_text(l) for l in lines[:6]))
        bare = head.replace("歳入歳出", "")
        if "歳出" in bare and "歳入" not in bare:
            kind = "exp"
        elif "歳入" in bare and "歳出" not in bare:
            kind = "rev"
        is_l = "当初予算額" in alltxt
        is_r = ("調定額" in alltxt or "支出済額" in alltxt) and not is_l
        if kind and is_l:
            seqs[kind].append((i, "L"))
        elif kind and is_r:
            seqs[kind].append((i, "R"))
    result = {"slug": slug, "municipality": tgt["municipality"],
              "general_range": [start + 1, end],
              "segment_pages": {k: len(v) for k, v in seqs.items()}, "kinds": {}}
    rec_kans, printed = {}, {}
    for knd in ("rev", "exp"):
        seq = seqs[knd]
        lpages = [i for i, s in seq if s == "L"]
        rpages = [i for i, s in seq if s == "R"]
        if not lpages or not rpages:
            result["kinds"][knd] = {"error": "spread L/R pages not found",
                                    "l_pages": len(lpages), "r_pages": len(rpages)}
            continue
        if knd == "rev":
            calL, _c1 = G.calibrate_side(all_pages, lpages, [
                ("budget_initial", "当初予算額"), ("budget_suppl", "補正予算額")])
            calR, _c2 = G.calibrate_side(all_pages, rpages, [
                ("setsu_amount", "金額"), ("settled", "調定額"),
                ("collected", "収入済額"), ("writeoff", "不納欠損額"),
                ("outstanding", "収入未済額")])
        else:
            calL, _c1 = G.calibrate_side(all_pages, lpages, [
                ("budget_initial", "当初予算額"), ("budget_suppl", "補正予算額")])
            calR, _c2 = G.calibrate_side(all_pages, rpages, [
                ("setsu_amount", "金額"), ("settled", "支出済額"),
                ("carryover", "翌年度繰越額"), ("unused", "不用額")])
        G.analyze_left(all_pages, lpages, calL)
        G.analyze_right(all_pages, rpages, calR)
        probs = []
        kans, grand = G.parse_spread(all_pages, seq, knd, calL, calR, probs)
        shaped = G.shape(kans, knd)
        val = G.validate(kans, knd, grand)
        result["kinds"][knd] = {
            "calibration": {
                "left_roles": calL.roles, "right_roles": calR.roles,
                "left_clusters": [round(c, 1) for c in calL.amount_clusters],
                "right_clusters": [round(c, 1) for c in calR.amount_clusters],
                "depth_bands": [round(b, 1) for b in calL.depth_bands],
                "setsu_no_band": list(calR.setsu_no_band) if calR.setsu_no_band else None},
            "validation": {"ok": val["ok"], "stats": val["stats"],
                           "setsu_total_yen": val["setsu_total_yen"],
                           "setsu_coverage_pct": val["setsu_coverage_pct"],
                           "grand": val["grand"],
                           "mismatch_count": len(val["mismatches"]),
                           "mismatches_sample": val["mismatches"][:20]},
            "problems": len(probs), "problems_sample": probs[:20]}
        rec_kans[knd] = (shaped, kans, probs, val)
        printed[knd] = grand
    result["ok"] = all(result["kinds"].get(k, {}).get("validation", {}).get("ok")
                       for k in ("rev", "exp"))
    seg = {"rev": [i for i, s in seqs["rev"]], "exp": [i for i, s in seqs["exp"]]}
    return result, rec_kans, printed, seg


if __name__ == "__main__":
    jobs = json.load(open(sys.argv[1], encoding="utf-8"))
    for job in jobs:
        r = run_job(job)
        print(job["slug"], "ok=", r.get("ok"),
              {k: (v.get("validation", {}).get("ok"), v.get("validation", {}).get("stats"),
                   v.get("validation", {}).get("setsu_coverage_pct"),
                   v.get("validation", {}).get("mismatch_count")) if "validation" in v else v
               for k, v in r.get("kinds", {}).items()}, flush=True)
