# -*- coding: utf-8 -*-
"""Layer-2 batch-4 (work C) driver: run the generalized adapter per
municipality from layer2_batch4_work/registry.json, validate internally,
and write Kashiwa-format outputs via the batch-2 task-2 writer.

Modes tried per job (existing adapter modes only; no new per-municipality
calibration): single (bbox), single_plumber, single_split (bbox +
split_numbers), halves (B2 split_halves on B2 segmentation), spread
(B2 run_spread logic), merge_y (T2). Outputs are written only when BOTH
revenue and expenditure validate exactly (setsu->moku->kou->kan sums equal
the printed totals to the yen, zero mismatches). src/layer2_general.py
defaults and the confirmed outputs of batches 1-3 are untouched.
By Melnus.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import layer2_general as G  # noqa: E402
import layer2_batch2_run as B2  # noqa: E402
import layer2_batch2_task2_run as T2  # noqa: E402

BASE = os.path.join(os.path.dirname(__file__), "..")
WORK4 = os.path.join(BASE, "layer2_batch4_work")
REG = json.load(open(os.path.join(WORK4, "registry.json"), encoding="utf-8"))
TARGETS = {t["slug"]: t for t in REG["targets"]}


def norm(s):
    return re.sub(r"\s+", "", s)


def load(slug, files, extractor="bbox", split_numbers=False):
    pages, src_docs, widths = T2.load_pages(slug, files, extractor, split_numbers)
    return pages, src_docs, widths


def kind_summary(result):
    out = {}
    for k, v in result.get("kinds", {}).items():
        if "validation" in v:
            out[k] = {"ok": v["validation"]["ok"], "stats": v["validation"]["stats"],
                      "coverage": v["validation"]["setsu_coverage_pct"],
                      "mismatches": v["validation"]["mismatch_count"],
                      "grand": v["validation"]["grand"]}
        else:
            out[k] = v
    return out


def finish(slug, tgt, files, src_docs, result, rec_kans, printed, method):
    result["ok"] = all(result["kinds"].get(k, {}).get("validation", {}).get("ok")
                        for k in ("rev", "exp"))
    if result["ok"]:
        outp = T2.write_outputs(slug, tgt, files, src_docs, rec_kans, printed, method)
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


def run_single(slug, files, extractor="bbox", split_numbers=False, seg_mode="b2"):
    tgt = TARGETS[slug]
    pages, src_docs, _w = load(slug, files, extractor, split_numbers)
    if seg_mode == "b2":
        seg = B2.segment_general(pages)
    else:
        seg = T2.segment_virtual(pages)
    result, rec_kans, printed = T2.run_kinds(slug, tgt, pages, seg)
    method = (f"{'pdfplumber words' if extractor == 'plumber' else 'pdftotext -bbox word coordinates'}"
              f"{' + split_numbers' if split_numbers else ''}; generalized adapter "
              "src/layer2_general.py (columns/bands auto-calibrated per document), "
              "driver src/layer2_batch4_run.py")
    return finish(slug, tgt, files, src_docs, result, rec_kans, printed, method)


def run_halves(slug, files):
    tgt = TARGETS[slug]
    pages, src_docs, _w = load(slug, files)
    vpages = B2.split_halves(pages)
    seg = B2.segment_general(vpages)
    result, rec_kans, printed = T2.run_kinds(slug, tgt, vpages, seg)
    method = ("pdftotext -bbox word coordinates; halves mode (A3 two-up pages split "
              "into virtual single pages); generalized adapter src/layer2_general.py, "
              "driver src/layer2_batch4_run.py")
    return finish(slug, tgt, files, src_docs, result, rec_kans, printed, method)


def run_spread(slug, files):
    tgt = TARGETS[slug]
    all_pages, src_docs = [], []
    for f in files:
        path = os.path.join(BASE, f["local_file"])
        tag = f"b4_{slug}_{os.path.basename(f['local_file'])}"
        pages = G.extract_pages(path, tag)
        pages = G.clean_words(pages)
        pages = G.normalize_split_numbers(pages)
        all_pages.extend(pages)
        src_docs.append({"url": f["url"], "file": f["local_file"], "role": f["role"],
                         "pages": len(pages)})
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
              "segment_pages": {k: len(v) for k, v in seqs.items()}, "kinds": {}}
    rec_kans, printed = {}, {}
    for knd in ("rev", "exp"):
        seq = seqs[knd]
        lpages = [i for i, s in seq if s == "L"]
        rpages = [i for i, s in seq if s == "R"]
        if not lpages or not rpages:
            result["kinds"][knd] = {"error": "spread L/R pages not found"}
            continue
        if knd == "rev":
            calL, _ = G.calibrate_side(all_pages, lpages, [
                ("budget_initial", "当初予算額"), ("budget_suppl", "補正予算額")])
            calR, _ = G.calibrate_side(all_pages, rpages, [
                ("setsu_amount", "金額"), ("settled", "調定額"),
                ("collected", "収入済額"), ("writeoff", "不納欠損額"),
                ("outstanding", "収入未済額")])
        else:
            calL, _ = G.calibrate_side(all_pages, lpages, [
                ("budget_initial", "当初予算額"), ("budget_suppl", "補正予算額")])
            calR, _ = G.calibrate_side(all_pages, rpages, [
                ("setsu_amount", "金額"), ("settled", "支出済額"),
                ("carryover", "翌年度繰越額"), ("unused", "不用額")])
        G.analyze_left(all_pages, lpages, calL)
        G.analyze_right(all_pages, rpages, calR)
        probs = []
        kans, grand = G.parse_spread(all_pages, seq, knd, calL, calR, probs)
        shaped = G.shape(kans, knd)
        val = G.validate(kans, knd, grand)
        result["kinds"][knd] = {
            "calibration": {"left_roles": calL.roles, "right_roles": calR.roles,
                            "left_clusters": [round(c, 1) for c in calL.amount_clusters],
                            "right_clusters": [round(c, 1) for c in calR.amount_clusters],
                            "depth_bands": [round(b, 1) for b in calL.depth_bands],
                            "setsu_no_band": calR.setsu_no_band},
            "validation": {"ok": val["ok"], "stats": val["stats"],
                           "setsu_total_yen": val["setsu_total_yen"],
                           "setsu_coverage_pct": val["setsu_coverage_pct"],
                           "grand": val["grand"],
                           "mismatch_count": len(val["mismatches"]),
                           "mismatches_sample": val["mismatches"][:20]},
            "problems": len(probs), "problems_sample": probs[:20]}
        rec_kans[knd] = (shaped, kans, probs, val)
        printed[knd] = grand
    method = ("pdftotext -bbox word coordinates; spread mode (left page hierarchy+budget, "
              "right page setsu+settled); generalized adapter src/layer2_general.py "
              "parse_spread, driver src/layer2_batch4_run.py")
    return finish(slug, tgt, files, src_docs, result, rec_kans, printed, method)


def run_merge_y(slug, files, shift=700.0):
    tgt = TARGETS[slug]
    pages, src_docs, _w = load(slug, files)
    start, end = T2.general_range(pages)
    if start is None:
        start, end = 0, len(pages)
    merged = []
    idxs = list(range(start, end))
    j = 0
    while j < len(idxs):
        nxt_is_right = j + 1 < len(idxs) and not T2._is_left_page(pages[idxs[j + 1]]) \
            and T2._has_settled_header(pages[idxs[j + 1]])
        if j + 1 < len(idxs) and (T2._is_left_page(pages[idxs[j]]) or nxt_is_right) \
                and not T2._is_left_page(pages[idxs[j + 1]]):
            li, ri = idxs[j], idxs[j + 1]
            merged.append(list(pages[li]) + [{**w, "x0": w["x0"] + shift, "x1": w["x1"] + shift}
                                             for w in pages[ri]])
            j += 2
        else:
            j += 1
    seg = T2.segment_virtual(merged, lo=0, hi=len(merged))
    result, rec_kans, printed = T2.run_kinds(slug, tgt, merged, seg)
    result["general_range_original_pages"] = [start + 1, end]
    result["merged_page_count"] = len(merged)
    method = ("pdftotext -bbox word coordinates; merge_y spread mode (left/right spread "
              "pages merged on shared y coordinates); generalized adapter "
              "src/layer2_general.py, driver src/layer2_batch4_run.py")
    return finish(slug, tgt, files, src_docs, result, rec_kans, printed, method)


MODES = {
    "single": lambda slug, files: run_single(slug, files),
    "single_seg": lambda slug, files: run_single(slug, files, seg_mode="virtual"),
    "single_plumber": lambda slug, files: run_single(slug, files, extractor="plumber"),
    "single_split": lambda slug, files: run_single(slug, files, split_numbers=True),
    "halves": run_halves,
    "spread": run_spread,
    "merge_y": run_merge_y,
}


def main():
    jobs = json.load(open(sys.argv[1], encoding="utf-8"))
    out_path = os.path.join(WORK4, "run_results.json")
    prev = []
    if os.path.exists(out_path):
        prev = json.load(open(out_path, encoding="utf-8"))
    by_key = {(p["slug"], p.get("mode")): p for p in prev}
    for job in jobs:
        slug = job["slug"]
        tgt = TARGETS[slug]
        files = [d for d in tgt["documents"] if d.get("local_file")]
        if job.get("roles"):
            files = [d for d in files if d["role"] in job["roles"]]
        if not files:
            print(slug, "no files", flush=True)
            continue
        for mode in job.get("modes", ["single"]):
            key = (slug, mode)
            try:
                r = MODES[mode](slug, files)
            except Exception as e:
                r = {"slug": slug, "municipality": tgt["municipality"], "ok": False,
                     "error": f"{type(e).__name__}: {e}", "kinds": {}}
            r["mode"] = mode
            by_key[key] = r
            print(slug, mode, "ok=", r.get("ok"), kind_summary(r), flush=True)
            json.dump(list(by_key.values()), open(out_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            if r.get("ok"):
                break


if __name__ == "__main__":
    main()
