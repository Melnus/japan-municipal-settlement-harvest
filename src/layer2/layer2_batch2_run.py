# -*- coding: utf-8 -*-
"""Layer-2 batch-2 (task1) driver: run the generalized adapter per municipality,
validate internally, and write Kashiwa-format outputs.

Segmentation (auto, recorded as calibration): a page is a general-account
detail page when it carries the detail-table headers (調定額 or 支出済額,
plus 区分) and the current section is the general account. Section switches
are detected from account title pages (…歳入歳出決算事項別明細書).
Kind (rev/exp) is detected from the header term on each page.
By Melnus.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import layer2_general as G  # noqa: E402

BASE = os.path.join(os.path.dirname(__file__), "..")
REG = json.load(open(os.path.join(BASE, "layer2_batch2_work/task1_registry.json"), encoding="utf-8"))
TARGETS = {t["slug"]: t for t in REG["targets"]}


def norm(s):
    return re.sub(r"\s+", "", s)


def segment_general(pages):
    """Return {'rev': [idx...], 'exp': [idx...]} for the general account."""
    out = {"rev": [], "exp": []}
    in_general = False
    seen_general_detail = False
    for i, words in enumerate(pages):
        lines = G.lines_of(words)
        head = norm("".join(G.line_text(l) for l in lines[:14]))
        alltxt = norm("".join(G.line_text(l) for l in lines))
        if "歳入歳出決算事項別明細書" in head or "歳入歳出決算事項別明細書" in head:
            if "一般会計" in head:
                in_general = True
            elif "特別会計" in head or "事業会計" in head:
                if seen_general_detail:
                    in_general = False
        is_detail = ("区分" in alltxt) and ("調定額" in alltxt or "支出済額" in alltxt)
        if is_detail and in_general:
            seen_general_detail = True
            if "調定額" in alltxt:
                out["rev"].append(i)
            elif "支出済額" in alltxt:
                out["exp"].append(i)
    # the general-account detail ends at its printed grand-total row
    # (歳入合計 / 歳出合計); anything after that is another account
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


def split_halves(pages):
    """Two-up spread pages (A3) -> virtual single pages (left, right)."""
    mx = max((w["x1"] for p in pages for w in p), default=0)
    if mx <= 900:
        return pages
    mid = mx / 2.0
    out = []
    for p in pages:
        left = [w for w in p if w["x1"] <= mid + 20]
        right = [{**w, "x0": w["x0"] - mid, "x1": w["x1"] - mid}
                 for w in p if w["x0"] >= mid - 20]
        out.append(left)
        out.append(right)
    return out


def run(slug, files, tag_prefix, extractor="bbox", split_numbers=False, halves=False):
    tgt = TARGETS[slug]
    all_pages = []
    src_docs = []
    for f in files:
        path = os.path.join(BASE, f["local_file"])
        tag = f"{tag_prefix}_{slug}_{os.path.basename(f['local_file'])}"
        if extractor == "plumber":
            pages = G.extract_pages_plumber(path, tag)
        else:
            pages = G.extract_pages(path, tag)
        pages = G.clean_words(pages)
        if split_numbers:
            pages = G.normalize_split_numbers(pages)
        if halves:
            pages = split_halves(pages)
        all_pages.extend(pages)
        src_docs.append({"url": f["url"], "file": f["local_file"], "role": f["role"],
                         "pages": len(pages)})
    seg = segment_general(all_pages)
    result = {"slug": slug, "municipality": tgt["municipality"],
              "segment_pages": {k: [i + 1 for i in v] for k, v in seg.items()},
              "kinds": {}}
    rec_kans = {}
    printed = {}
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
                "setsu_no_band": cal.setsu_no_band,
            },
            "validation": {"ok": val["ok"], "stats": val["stats"],
                           "setsu_total_yen": val["setsu_total_yen"],
                           "setsu_coverage_pct": val["setsu_coverage_pct"],
                           "grand": val["grand"],
                           "mismatch_count": len(val["mismatches"]),
                           "mismatches_sample": val["mismatches"][:20]},
            "problems": len(probs),
            "problems_sample": probs[:20],
        }
        rec_kans[kind] = (shaped, kans, probs)
        printed[kind] = grand
    ok = all(result["kinds"].get(k, {}).get("validation", {}).get("ok") for k in ("rev", "exp"))
    result["ok"] = ok
    if ok:
        rec = {
            "municipality": tgt["municipality"], "municipality_code": tgt["municipality_code"],
            "prefecture": tgt["prefecture"], "fiscal_year": 2024,
            "account": "一般会計", "unit": "yen",
            "source": {"document": "令和6年度歳入歳出決算書（歳入歳出決算事項別明細書）",
                       "documents": src_docs,
                       "extraction_method": "pdftotext -bbox word coordinates; generalized adapter src/layer2_general.py (columns/bands auto-calibrated per document)"},
            "expenditure": rec_kans["exp"][0], "revenue": rec_kans["rev"][0],
            "printed_totals": {"expenditure_grand_total_yen": printed.get("exp"),
                               "revenue_grand_total_yen": printed.get("rev")},
            "parse_problems": {"expenditure": rec_kans["exp"][2], "revenue": rec_kans["rev"][2]},
        }
        outp = os.path.join(BASE, "layer2", f"FY2024-layer2_{slug}.json")
        json.dump(rec, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        val_out = {"internal_qa": {}, "coverage": {}}
        for kind, key in (("exp", "expenditure"), ("rev", "revenue")):
            kv = result["kinds"][kind]["validation"]
            val_out["internal_qa"][key] = {"ok": kv["ok"], "stats": kv["stats"],
                                           "mismatch_count": kv["mismatch_count"],
                                           "mismatches_sample": kv["mismatches_sample"],
                                           "grand": kv["grand"]}
            val_out["coverage"][key] = {"setsu_total_yen": kv["setsu_total_yen"],
                                        "setsu_coverage_pct": kv["setsu_coverage_pct"]}
        val_out["layer1_reference"] = {
            "layer1_ordinary_account_expenditure_thousand_yen": tgt["layer1_expenditure_thousand_yen"],
            "note": "第1層は普通会計、第2層は一般会計。基盤差があるため一致は期待しない（参考値）。"}
        json.dump(val_out, open(os.path.join(BASE, "layer2", f"FY2024-layer2_{slug}_validation.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        # preserved layout text for the detail pages used
        txt_dir = os.path.join(BASE, "layer2", "text")
        os.makedirs(txt_dir, exist_ok=True)
        for f in files:
            src = os.path.join(BASE, f["local_file"])
            dst = os.path.join(txt_dir, f"FY2024_{slug}_{os.path.basename(f['local_file'])}.txt")
            if not os.path.exists(dst):
                subprocess.run(["pdftotext", "-layout", src, dst],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


def run_spread(slug, files, tag_prefix):
    """Spread layout: left page = hierarchy + budget columns, right page =
    setsu + settled columns, alternating in one PDF."""
    tgt = TARGETS[slug]
    all_pages = []
    src_docs = []
    for f in files:
        path = os.path.join(BASE, f["local_file"])
        tag = f"{tag_prefix}_{slug}_{os.path.basename(f['local_file'])}"
        pages = G.extract_pages(path, tag)
        pages = G.clean_words(pages)
        pages = G.normalize_split_numbers(pages)
        all_pages.extend(pages)
        src_docs.append({"url": f["url"], "file": f["local_file"], "role": f["role"],
                         "pages": len(pages)})
    # general-account range from account title pages
    start = None
    end = len(all_pages)
    for i, p in enumerate(all_pages):
        head = norm("".join(G.line_text(l) for l in G.lines_of(p)[:14]))
        if "歳入歳出決算事項別明細書" in head:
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
    rec_kans = {}
    printed = {}
    for knd in ("rev", "exp"):
        seq = seqs[knd]
        lpages = [i for i, s in seq if s == "L"]
        rpages = [i for i, s in seq if s == "R"]
        if not lpages or not rpages:
            result["kinds"][knd] = {"error": "spread L/R pages not found"}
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
                "setsu_no_band": calR.setsu_no_band},
            "validation": {"ok": val["ok"], "stats": val["stats"],
                           "setsu_total_yen": val["setsu_total_yen"],
                           "setsu_coverage_pct": val["setsu_coverage_pct"],
                           "grand": val["grand"],
                           "mismatch_count": len(val["mismatches"]),
                           "mismatches_sample": val["mismatches"][:20]},
            "problems": len(probs), "problems_sample": probs[:20]}
        rec_kans[knd] = (shaped, kans, probs)
        printed[knd] = grand
    ok = all(result["kinds"].get(k, {}).get("validation", {}).get("ok") for k in ("rev", "exp"))
    result["ok"] = ok
    if ok:
        rec = {
            "municipality": tgt["municipality"], "municipality_code": tgt["municipality_code"],
            "prefecture": tgt["prefecture"], "fiscal_year": 2024,
            "account": "一般会計", "unit": "yen",
            "source": {"document": "令和6年度歳入歳出決算書（歳入歳出決算事項別明細書）",
                       "documents": src_docs,
                       "extraction_method": "pdftotext -bbox word coordinates; spread-mode adapter src/layer2_general.py parse_spread (left page hierarchy+budget, right page setsu+settled)"},
            "expenditure": rec_kans["exp"][0], "revenue": rec_kans["rev"][0],
            "printed_totals": {"expenditure_grand_total_yen": printed.get("exp"),
                               "revenue_grand_total_yen": printed.get("rev")},
            "parse_problems": {"expenditure": rec_kans["exp"][2], "revenue": rec_kans["rev"][2]},
        }
        json.dump(rec, open(os.path.join(BASE, "layer2", f"FY2024-layer2_{slug}.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        val_out = {"internal_qa": {}, "coverage": {}}
        for knd, key in (("exp", "expenditure"), ("rev", "revenue")):
            kv = result["kinds"][knd]["validation"]
            val_out["internal_qa"][key] = {"ok": kv["ok"], "stats": kv["stats"],
                                           "mismatch_count": kv["mismatch_count"],
                                           "mismatches_sample": kv["mismatches_sample"],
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
        result["outputs"] = [f"layer2/FY2024-layer2_{slug}.json"]
    return result


if __name__ == "__main__":
    jobs = json.load(open(sys.argv[1], encoding="utf-8")) if len(sys.argv) > 1 else []
    results = []
    for job in jobs:
        tgt = TARGETS[job["slug"]]
        files = [d for d in tgt["documents"] if d.get("local_file")]
        if job.get("roles"):
            files = [d for d in files if d["role"] in job["roles"]]
        if job.get("mode") == "spread":
            r = run_spread(job["slug"], files, "b2")
            results.append(r)
            print(job["slug"], "spread ok=", r["ok"],
                  {k: (v.get("validation", {}).get("ok"), v.get("validation", {}).get("stats"),
                       v.get("validation", {}).get("setsu_coverage_pct")) if "validation" in v else v
                   for k, v in r["kinds"].items()}, flush=True)
            continue
        r = run(job["slug"], files, "b2", extractor=job.get("extractor", "bbox"),
                split_numbers=job.get("split_numbers", False),
                halves=job.get("halves", False))
        results.append(r)
        print(job["slug"], "ok=", r["ok"],
              {k: (v.get("validation", {}).get("ok"), v.get("validation", {}).get("stats"),
                   v.get("validation", {}).get("setsu_coverage_pct")) for k, v in r["kinds"].items()},
              flush=True)
    out = os.path.join(BASE, "layer2_batch2_work", "run_results.json")
    prev = []
    if os.path.exists(out):
        prev = json.load(open(out, encoding="utf-8"))
    prev = [p for p in prev if p["slug"] not in {r["slug"] for r in results}] + results
    json.dump(prev, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)




