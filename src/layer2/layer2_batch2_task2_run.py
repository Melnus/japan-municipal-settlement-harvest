# -*- coding: utf-8 -*-
"""Layer-2 batch-2 (task 2) driver: calibration retries for the 7 batch-1
validation-failed municipalities. Offline only; sources already fetched.
(src/layer2_batch2_run.py belongs to batch-2 task 1 and is not touched.)

New page modes live here (batch-1 driver untouched, adapter defaults
unchanged):
  halves2 : two-up pages split at each original page's own width/2, with
            the general-account range determined on the UNSPLIT pages
            (account title/divider pages), so a title page spanning the
            split cannot break section detection (kita, toshima).
  merge_y : spread variant whose left page carries hierarchy + budget +
            setsu names and whose right page carries the setsu amount +
            settled columns at the SAME y coordinates; the pair is merged
            into one wide virtual page (right side shifted right) and fed
            to the standard single-page parser (shimonoseki, asahikawa).
Outputs are written only when both kinds validate exactly (same rule and
same format as batch 1). By Melnus.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import layer2_general as G  # noqa: E402

BASE = os.path.join(os.path.dirname(__file__), "..")
REG = json.load(open(os.path.join(BASE, "layer2_batch1_sources.json"), encoding="utf-8"))
TARGETS = {t["slug"]: t for t in REG["targets"]}


def norm(s):
    return re.sub(r"\s+", "", s)


def page_widths(tag):
    xml_path = os.path.join(G.WORK, tag + ".bbox.xml")
    widths = []
    if os.path.exists(xml_path):
        with open(xml_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = G.PAGE_RE.search(line)
                if m:
                    widths.append(float(m.group(1)))
    return widths


def split_halves_b2(pages, widths):
    out = []
    for i, p in enumerate(pages):
        w = widths[i] if i < len(widths) and widths[i] else max((x["x1"] for x in p), default=0)
        mid = w / 2.0
        left = [x for x in p if x["x1"] <= mid + 20]
        right = [{**x, "x0": x["x0"] - mid, "x1": x["x1"] - mid}
                 for x in p if x["x0"] >= mid - 20]
        out.append(left)
        out.append(right)
    return out


OTHER_ACCOUNT = ("国民健康保険", "介護保険", "後期高齢者", "特別会計", "事業会計")


def general_range(pages):
    start = None
    end = len(pages)
    seen_title = False
    for i, words in enumerate(pages):
        head = norm("".join(G.line_text(l) for l in G.lines_of(words)[:14]))
        is_title = "歳入歳出決算事項別明細書" in head or "歳入歳出決算事項別明細書" in head
        if is_title and len(head) <= 60:
            seen_title = True
        if start is None:
            if is_title and "一般会計" in head:
                start = i
            elif seen_title and len(head) <= 12 and "一般会計" in head \
                    and not any(a in head for a in OTHER_ACCOUNT):
                start = i
        elif is_title and any(a in head for a in OTHER_ACCOUNT):
            end = i
            break
        elif len(head) <= 14 and any(a in head for a in OTHER_ACCOUNT):
            end = i
            break
    return start, end


def segment_virtual(pages, lo=0, hi=None):
    out = {"rev": [], "exp": []}
    for i, words in enumerate(pages):
        if i < lo or (hi is not None and i >= hi):
            continue
        lines = G.lines_of(words)
        alltxt = norm("".join(G.line_text(l) for l in lines))
        is_detail = ("区分" in alltxt or "予算現額" in alltxt) and \
            ("調定額" in alltxt or "支出済額" in alltxt)
        if not is_detail:
            continue
        head = norm("".join(G.line_text(l) for l in lines[:6]))
        if any(a in head for a in OTHER_ACCOUNT) and "一般会計" not in head:
            continue
        if "調定額" in alltxt:
            out["rev"].append(i)
        elif "支出済額" in alltxt:
            out["exp"].append(i)
    for kind, marker in (("rev", "歳入合計"), ("exp", "歳出合計")):
        cut = []
        for j, i in enumerate(out[kind]):
            cut.append(i)
            if j >= 10:
                lines = G.lines_of(pages[i])
                if marker in norm("".join(G.line_text(l) for l in lines)):
                    break
        out[kind] = cut
    return out


def write_outputs(slug, tgt, files, src_docs, rec_kans, printed, method):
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
    for f in files:
        src = os.path.join(BASE, f["local_file"])
        dst = os.path.join(txt_dir, f"FY2024_{slug}_{os.path.basename(f['local_file'])}.txt")
        if not os.path.exists(dst):
            subprocess.run(["pdftotext", "-layout", src, dst],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return outp


def load_pages(slug, files, extractor, split_numbers):
    all_pages, src_docs, widths_all = [], [], []
    for f in files:
        path = os.path.join(BASE, f["local_file"])
        tag = f"b2_{slug}_{os.path.basename(f['local_file'])}"
        if extractor == "plumber":
            pages = G.extract_pages_plumber(path, tag)
            widths = [0] * len(pages)
        else:
            pages = G.extract_pages(path, tag)
            widths = page_widths(tag)
        pages = G.clean_words(pages)
        if split_numbers:
            pages = G.normalize_split_numbers(pages)
        all_pages.extend(pages)
        widths_all.extend(widths if len(widths) == len(pages) else [0] * len(pages))
        src_docs.append({"url": f["url"], "file": f["local_file"], "role": f["role"],
                         "pages": len(pages)})
    return all_pages, src_docs, widths_all


def run_kinds(slug, tgt, all_pages, seg):
    result = {"slug": slug, "municipality": tgt["municipality"],
              "segment_pages": {k: [i + 1 for i in v] for k, v in seg.items()}, "kinds": {}}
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
                "setsu_no_band": cal.setsu_no_band},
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


def run_halves2(slug, files, extractor="bbox", split_numbers=False):
    tgt = TARGETS[slug]
    pages, src_docs, widths = load_pages(slug, files, extractor, split_numbers)
    start, end = general_range(pages)
    if start is None:
        return {"slug": slug, "municipality": tgt["municipality"], "ok": False,
                "error": "general-account range not found", "kinds": {}}
    vpages = split_halves_b2(pages, widths)
    seg = segment_virtual(vpages, lo=2 * start, hi=2 * end)
    result, rec_kans, printed = run_kinds(slug, tgt, vpages, seg)
    result["general_range_original_pages"] = [start + 1, end]
    if result["ok"]:
        outp = write_outputs(slug, tgt, files, src_docs, rec_kans, printed,
                             "pdftotext -bbox word coordinates; batch-2 task2 halves2 mode "
                             "(per-page-width split, general range from unsplit title pages); "
                             "generalized adapter src/layer2_general.py")
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


def indent_depth_transform(pages):
    """Layouts where kan/kou/moku numbers share one x column and the
    depth is carried by the NAME indentation: move each line's leading
    row-number token to just left of its name token, so the adapter's
    depth bands cluster on name indentation instead."""
    out = []
    for words in pages:
        by_id = {id(w): dict(w) for w in words}
        for ws in G.lines_of(words):
            lead = None
            for w in ws:
                if G.tok_no(w) is not None:
                    lead = w
                    break
                if not G.is_num(w["text"]):
                    break
            if lead is None:
                continue
            name_toks = [w for w in ws if w["x0"] > lead["x0"]
                         and not G.is_num(w["text"]) and G.tok_no(w) is None]
            if name_toks:
                nx = name_toks[0]["x0"]
                by_id[id(lead)]["x0"] = nx - 12
                by_id[id(lead)]["x1"] = nx - 2
        out.append(list(by_id.values()))
    return out


def run_range_single(slug, files, extractor="bbox", split_numbers=False, indent_depth=False):
    """Wide single pages (A3) whose only batch-1 failure was segmentation:
    restrict detail segmentation to the general-account range taken from
    the unsplit title pages, then run the standard single-page parser."""
    tgt = TARGETS[slug]
    pages, src_docs, widths = load_pages(slug, files, extractor, split_numbers)
    if indent_depth:
        pages = indent_depth_transform(pages)
    start, end = general_range(pages)
    if start is None:
        return {"slug": slug, "municipality": tgt["municipality"], "ok": False,
                "error": "general-account range not found", "kinds": {}}
    seg = segment_virtual(pages, lo=start, hi=end)
    result, rec_kans, printed = run_kinds(slug, tgt, pages, seg)
    result["general_range_original_pages"] = [start + 1, end]
    if result["ok"]:
        outp = write_outputs(slug, tgt, files, src_docs, rec_kans, printed,
                             "pdftotext -bbox word coordinates; batch-2 task2 range_single mode "
                             "(general range from unsplit title pages); "
                             "generalized adapter src/layer2_general.py")
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


def _is_left_page(words):
    t = norm("".join(G.line_text(l) for l in G.lines_of(words)))
    return "当初予算額" in t and "調定額" not in t and "支出済額" not in t


def _has_settled_header(words):
    t = norm("".join(G.line_text(l) for l in G.lines_of(words)))
    return ("調定額" in t or "支出済額" in t) and "当初予算額" not in t


def run_merge_y(slug, files, shift=700.0, extractor="bbox", split_numbers=False, y_crop=0.0):
    tgt = TARGETS[slug]
    pages, src_docs, widths = load_pages(slug, files, extractor, split_numbers)
    if y_crop:
        pages = [[w for w in p if w["y0"] >= y_crop] for p in pages]
    start, end = general_range(pages)
    if start is None:
        start, end = 0, len(pages)
    merged = []
    idxs = list(range(start, end))
    j = 0
    while j < len(idxs):
        nxt_is_right = j + 1 < len(idxs) and not _is_left_page(pages[idxs[j + 1]]) \
            and _has_settled_header(pages[idxs[j + 1]])
        if j + 1 < len(idxs) and (_is_left_page(pages[idxs[j]]) or nxt_is_right) \
                and not _is_left_page(pages[idxs[j + 1]]):
            li, ri = idxs[j], idxs[j + 1]
            merged.append(list(pages[li]) + [{**w, "x0": w["x0"] + shift, "x1": w["x1"] + shift}
                                             for w in pages[ri]])
            j += 2
        else:
            j += 1
    seg = segment_virtual(merged, lo=0, hi=len(merged))
    result, rec_kans, printed = run_kinds(slug, tgt, merged, seg)
    result["general_range_original_pages"] = [start + 1, end]
    result["merged_page_count"] = len(merged)
    if result["ok"]:
        outp = write_outputs(slug, tgt, files, src_docs, rec_kans, printed,
                             "pdftotext -bbox word coordinates; batch-2 task2 merge_y spread mode "
                             "(left/right spread pages merged on shared y coordinates); "
                             "generalized adapter src/layer2_general.py")
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


def run_single2(slug, files, extractor="bbox", split_numbers=False):
    import layer2_batch1_run as B1
    tgt = TARGETS[slug]
    pages, src_docs, widths = load_pages(slug, files, extractor, split_numbers)
    seg = B1.segment_general(pages)
    result, rec_kans, printed = run_kinds(slug, tgt, pages, seg)
    if result["ok"]:
        outp = write_outputs(slug, tgt, files, src_docs, rec_kans, printed,
                             "pdftotext -bbox word coordinates; generalized adapter "
                             "src/layer2_general.py (batch-2 task2 single-mode retry)")
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


if __name__ == "__main__":
    jobs = json.load(open(sys.argv[1], encoding="utf-8"))
    results = []
    for job in jobs:
        tgt = TARGETS[job["slug"]]
        files = [d for d in tgt["documents"] if d.get("local_file")]
        if job.get("roles"):
            files = [d for d in files if d["role"] in job["roles"]]
        mode = job.get("mode", "single2")
        if mode == "halves2":
            r = run_halves2(job["slug"], files, extractor=job.get("extractor", "bbox"),
                            split_numbers=job.get("split_numbers", False))
        elif mode == "merge_y":
            r = run_merge_y(job["slug"], files, shift=job.get("shift", 700.0),
                            extractor=job.get("extractor", "bbox"),
                            split_numbers=job.get("split_numbers", False),
                            y_crop=job.get("y_crop", 0.0))
        elif mode == "range_single":
            r = run_range_single(job["slug"], files, extractor=job.get("extractor", "bbox"),
                                 split_numbers=job.get("split_numbers", False),
                                 indent_depth=job.get("indent_depth", False))
        else:
            r = run_single2(job["slug"], files, extractor=job.get("extractor", "bbox"),
                            split_numbers=job.get("split_numbers", False))
        r["mode"] = mode
        results.append(r)
        print(job["slug"], mode, "ok=", r.get("ok"),
              {k: (v.get("validation", {}).get("ok"), v.get("validation", {}).get("stats"),
                   v.get("validation", {}).get("setsu_coverage_pct"),
                   v.get("validation", {}).get("mismatch_count")) if "validation" in v else v
               for k, v in r.get("kinds", {}).items()}, flush=True)
    os.makedirs(os.path.join(BASE, "layer2_batch2_work"), exist_ok=True)
    out = os.path.join(BASE, "layer2_batch2_work", "task2_run_results.json")
    prev = []
    if os.path.exists(out):
        prev = json.load(open(out, encoding="utf-8"))
    prev = [p for p in prev if p["slug"] not in {r["slug"] for r in results}] + results
    json.dump(prev, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
