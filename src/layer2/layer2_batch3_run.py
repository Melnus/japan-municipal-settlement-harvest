# -*- coding: utf-8 -*-
"""Layer-2 batch-3 driver: page-top context/header skipping options.

New options (defaults in src/layer2_general.py and the batch-1/2 drivers
are untouched; the confirmed 6 municipalities are not re-run):

  strip_context_lines(pages)
      Stage 1, applied before segmentation. Removes whole lines that
      carry no amounts and are pure page furniture:
        - hierarchy context lines repeated at page tops/bottoms
          (lines starting with （款）/（項）/（目）/(款)/(項)/(目) or
          （一般会計）), which otherwise trip segment_virtual's
          other-account guard when the current kou name itself contains
          特別会計 (asahikawa revenue p.35: （項）2特別会計繰入金);
        - pure page-number lines (all tokens numeric / dash numbers).
  strip_top_headers(pages, cal)
      Stage 2, applied after calibration, for the parse pass only.
      Removes, at each page top, the contiguous lines above the first
      data line when they consist of column-header vocabulary and carry
      no amount-role token. Prevents the bare-number `pending` trap
      (page-number line + header fragments -> phantom moku node that
      adsorbs the continuation setsu of the previous page's last moku:
      shimonoseki) and name pollution from header fragments.
  split_fused_name_amount(pages)
      Token preprocessing (minato): pdfplumber sometimes fuses a setsu
      name and its amount into one token ('扶助費13,117,546,000'); the
      amount then maps to no column role and the whole row is lost.
      Splits such tokens back into name + amount at the proportional
      x position (right edge preserved, so column mapping is unchanged).

Outputs are written only when both kinds validate exactly (same rule and
format as batches 1-2). No numeric fitting toward printed totals.
By Melnus.
"""
import inspect
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import layer2_general as G  # noqa: E402
import layer2_batch2_task2_run as T2  # noqa: E402
import layer2_batch2_run as B2  # noqa: E402

BASE = T2.BASE
WORK3 = os.path.join(BASE, "layer2_batch3_work")
os.makedirs(WORK3, exist_ok=True)

TARGETS = T2.TARGETS

# ---------------------------------------------------------------------------
# Stage 1: context lines + page-number lines
# ---------------------------------------------------------------------------

_CTX_PREFIX = ("（款）", "（項）", "（目）", "(款)", "(項)", "(目)", "（一般会計）")
_PAGENUM = re.compile(r"^[－―-]?\d{1,4}[－―-]?$")


def _line_is_amount_free(ws):
    return not any(G.is_num(w["text"]) and ("," in w["text"] or len(w["text"]) >= 5)
                   for w in ws)


def strip_context_lines(pages):
    out = []
    for words in pages:
        drop_ids = set()
        for ws in G.lines_of(words):
            txt = G.line_text(ws).replace(" ", "")
            if not _line_is_amount_free(ws):
                continue
            if txt.startswith(_CTX_PREFIX):
                drop_ids.update(id(w) for w in ws)
                continue
            if ws and all(_PAGENUM.match(w["text"].replace(" ", "")) or
                          w["text"] in ("－", "―", "-") for w in ws):
                drop_ids.update(id(w) for w in ws)
        out.append([w for w in words if id(w) not in drop_ids])
    return out


# ---------------------------------------------------------------------------
# Stage 2: page-top column-header fragment lines (parse pass only)
# ---------------------------------------------------------------------------

_HEADER_KW = ("予算現額", "当初", "補正", "継続費", "繰越", "流用", "増減",
              "予備費", "区分", "金額", "支出済額", "調定額", "収入済額",
              "不納欠損額", "収入未済額", "翌年度", "逓次", "明許", "事故",
              "不用額", "備考", "単位", "科目名")
_TITLE_ONLY = {"歳出", "歳入", "款", "項", "目", "節"}


def strip_top_headers(pages, cal):
    def has_amount_role(ws):
        return any(G.is_num(w["text"]) and cal.role_of(w["x1"]) for w in ws)

    def has_setsu_no(ws):
        return bool(cal.setsu_no_band) and any(
            G.tok_no(w) is not None and cal.setsu_no_band[0] <= w["x0"] <= cal.setsu_no_band[1]
            for w in ws)

    out = []
    for words in pages:
        drop_ids = set()
        for ws in G.lines_of(words):
            if has_amount_role(ws) or has_setsu_no(ws):
                break  # first data line: stop stripping this page
            txt = G.line_text(ws).replace(" ", "")
            if any(G.is_num(w["text"]) and ("," in w["text"] or len(w["text"]) >= 5)
                   for w in ws):
                break  # numeric line that is not role-mapped: be careful
            if txt in _TITLE_ONLY or any(k in txt for k in _HEADER_KW):
                drop_ids.update(id(w) for w in ws)
                continue
            break  # non-header line (e.g. name continuation): stop
        out.append([w for w in words if id(w) not in drop_ids])
    return out


# ---------------------------------------------------------------------------
# Minato: split fused name+amount tokens
# ---------------------------------------------------------------------------

_FUSED = re.compile(r"^([^\d,△]+?)(△?)([0-9]{1,3}(?:,[0-9]{3})+)(△?)$")


def split_fused_name_amount(pages):
    out = []
    for words in pages:
        nw = []
        for w in words:
            m = _FUSED.match(w["text"])
            if m and not G.NUM.match(w["text"]):
                name, pre, digits, post = m.groups()
                amt = ("△" if (pre or post) else "") + digits
                width = w["x1"] - w["x0"]
                cw = width / max(len(w["text"]), 1)
                ax0 = w["x1"] - cw * len(digits) - (cw if post else 0)
                nw.append({**w, "x1": ax0, "text": name})
                nw.append({**w, "x0": ax0, "text": amt})
            else:
                nw.append(w)
        out.append(nw)
    return out


# ---------------------------------------------------------------------------
# Blank-budget setsu rows (shimonoseki revenue): a setsu row whose budget
# （金額） column is blank carries only the settled/collected tokens, so the
# stock parser parks it as a name-only pending setsu and the row is lost.
# parse_single_b3 is G.parse_single with one added branch, gated by the
# ATTACH_BLANK_BUDGET_SETSU flag in its namespace: such a line (setsu-band
# number + settled token + no setsu_amount token) is attached immediately
# as a setsu with budget_yen=None. G.parse_single itself is unchanged.
# ---------------------------------------------------------------------------

def _build_parse_single_b3():
    src = inspect.getsource(G.parse_single)
    anchor = '''                    pending_setsu = {"no": (tok_no(cand0[-1]) if tok_no(cand0[-1]) is not None else num_no(cand0[-1]["text"])), "name": nm_s, "page": pno}
                    continue'''
    assert anchor in src, "parse_single anchor not found"
    block = '''                    if ATTACH_BLANK_BUDGET_SETSU and "settled" in am and cur[2] is not None:
                        nm_b = "".join(w["text"] for w in ws
                                       if cand0[-1]["x1"] <= w["x0"] and not is_num(w["text"])
                                       and w["x1"] < cal.amount_clusters[cal.roles["settled"]] - 40)
                        s = {"no": (tok_no(cand0[-1]) if tok_no(cand0[-1]) is not None else num_no(cand0[-1]["text"])), "name": nm_b, "page": pno,
                             "budget_yen": None, "settled_yen": am.get("settled"),
                             "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                             "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                             "outstanding_yen": am.get("outstanding")}
                        cur[2]["setsus"].append(s)
                        cur_setsu = s
                        continue
''' + anchor
    src = src.replace(anchor, block)
    src = src.replace("def parse_single(", "def parse_single_b3(", 1)
    ns = dict(vars(G))
    ns["ATTACH_BLANK_BUDGET_SETSU"] = False
    exec(compile(src, "parse_single_b3", "exec"), ns)
    return ns


_B3_NS = _build_parse_single_b3()
parse_single_b3 = _B3_NS["parse_single_b3"]


# ---------------------------------------------------------------------------
# merge_y with batch-3 options
# ---------------------------------------------------------------------------

def merge_pages(pages, shift):
    merged = []
    j = 0
    idxs = list(range(len(pages)))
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
    return merged


def run_kinds_b3(slug, tgt, pages, seg, method, files, src_docs,
                 attach_blank_budget_kinds=()):
    result = {"slug": slug, "municipality": tgt["municipality"],
              "segment_pages": {k: [i + 1 for i in v] for k, v in seg.items()}, "kinds": {}}
    rec_kans, printed = {}, {}
    for kind in ("rev", "exp"):
        idxs = seg[kind]
        if not idxs:
            result["kinds"][kind] = {"error": "no general-account detail pages detected"}
            continue
        cal, centers = G.calibrate(pages, idxs, kind)
        G.analyze_rows(pages, idxs, kind, cal)
        parse_pages = strip_top_headers(pages, cal)
        probs = []
        _B3_NS["ATTACH_BLANK_BUDGET_SETSU"] = kind in attach_blank_budget_kinds
        kans, grand = parse_single_b3(parse_pages, idxs, kind, cal, probs)
        _B3_NS["ATTACH_BLANK_BUDGET_SETSU"] = False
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
    if result["ok"]:
        outp = T2.write_outputs(slug, tgt, files, src_docs, rec_kans, printed, method)
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


def run_merge_y_b3(slug, files, shift=700.0, extractor="bbox", split_numbers=False,
                   attach_blank_budget_kinds=()):
    tgt = TARGETS[slug]
    pages, src_docs, _w = T2.load_pages(slug, files, extractor, split_numbers)
    start, end = T2.general_range(pages)
    if start is None:
        start, end = 0, len(pages)
    ranged = pages[start:end]
    merged = merge_pages(ranged, shift)
    merged = strip_context_lines(merged)
    seg = T2.segment_virtual(merged, lo=0, hi=len(merged))
    method = ("pdftotext -bbox word coordinates; merge_y spread mode + batch-3 options "
              "(strip_context_lines before segmentation, strip_top_headers for parse"
              + (", attach_blank_budget_setsu for " + "/".join(sorted(attach_blank_budget_kinds))
                 if attach_blank_budget_kinds else "")
              + "); generalized adapter src/layer2_general.py, driver src/layer2_batch3_run.py")
    result = run_kinds_b3(slug, tgt, merged, seg, method, files, src_docs,
                          attach_blank_budget_kinds=attach_blank_budget_kinds)
    result["general_range_original_pages"] = [start + 1, end]
    result["merged_page_count"] = len(merged)
    result["mode"] = "merge_y_b3"
    return result


def run_minato_b3(slug, files):
    tgt = TARGETS[slug]
    all_pages, src_docs = [], []
    for f in files:
        path = os.path.join(BASE, f["local_file"])
        tag = f"b2_{slug}_{os.path.basename(f['local_file'])}"
        pages = G.extract_pages_plumber(path, tag)
        pages = G.clean_words(pages)
        pages = G.normalize_split_numbers(pages)
        pages = split_fused_name_amount(pages)
        all_pages.extend(pages)
        src_docs.append({"url": f["url"], "file": f["local_file"], "role": f["role"],
                         "pages": len(pages)})
    all_pages = strip_context_lines(all_pages)
    seg = B2.segment_general(all_pages)
    method = ("pdfplumber words; batch-3 options (split_fused_name_amount, "
              "strip_context_lines, strip_top_headers for parse); "
              "generalized adapter src/layer2_general.py, driver src/layer2_batch3_run.py")
    result = run_kinds_b3(slug, tgt, all_pages, seg, method, files, src_docs)
    result["mode"] = "single_plumber_b3"
    return result


if __name__ == "__main__":
    jobs = json.load(open(sys.argv[1], encoding="utf-8"))
    results = []
    for job in jobs:
        tgt = TARGETS[job["slug"]]
        files = [d for d in tgt["documents"] if d.get("local_file")]
        if job.get("roles"):
            files = [d for d in files if d["role"] in job["roles"]]
        mode = job.get("mode", "merge_y_b3")
        if mode == "merge_y_b3":
            r = run_merge_y_b3(job["slug"], files, shift=job.get("shift", 700.0),
                               extractor=job.get("extractor", "bbox"),
                               split_numbers=job.get("split_numbers", False),
                               attach_blank_budget_kinds=tuple(job.get("attach_blank_budget_kinds", ())))
        elif mode == "single_plumber_b3":
            r = run_minato_b3(job["slug"], files)
        else:
            raise SystemExit(f"unknown mode {mode}")
        results.append(r)
        print(job["slug"], mode, "ok=", r.get("ok"),
              {k: (v.get("validation", {}).get("ok"), v.get("validation", {}).get("stats"),
                   v.get("validation", {}).get("setsu_coverage_pct"),
                   v.get("validation", {}).get("mismatch_count")) if "validation" in v else v
               for k, v in r.get("kinds", {}).items()}, flush=True)
    out = os.path.join(WORK3, "batch3_run_results.json")
    prev = []
    if os.path.exists(out):
        prev = json.load(open(out, encoding="utf-8"))
    prev = [p for p in prev if p["slug"] not in {r["slug"] for r in results}] + results
    json.dump(prev, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
