# -*- coding: utf-8 -*-
"""Layer-2 batch-4 driver, work A+B (parser-extension track).

NOTE: src/layer2_batch4_run.py is the work-C track's driver (created in
parallel); this A+B track therefore lives in layer2_batch4_ab_run.py so
neither track overwrites the other. All new behaviour is gated behind
options in THIS driver; src/layer2_general.py defaults and the
confirmed 9 municipalities' outputs are untouched. No numeric fitting
toward printed totals: amounts are transcribed as printed; mismatches
are recorded with both printed and extracted values.

Options implemented:
  exclude_segment_pages : drop merged-virtual page indexes from one
      kind's segment before calibration (funabashi exp: the kan/kou
      summary table pages merged pp.4-5 poisoned calibration).
  strip_context_lines_safe : B3 strip_context_lines variant whose
      page-number-line rule only fires for <=2-token lines (the B3 rule
      also dropped a genuine setsu amount line '300 300 0' in funabashi).
  depth_bands_from_name_lines : when analyze_rows finds no depth bands
      because hierarchy name lines carry no amounts (funabashi exp:
      name line / amount line split), derive the bands from the lead
      tokens of amount-free name lines.
  split_mixed_lines : in merge_y pages, a hierarchy name line that
      shares its y-line only with right-page numeric tokens has those
      right-page tokens shifted down one line, so the name line can
      form a pending hierarchy row (funabashi exp).
  parse_single_b4 patches (flags in the exec namespace):
      PENDING_REQUIRES_SETTLED - a pending (name-first) hierarchy row
          is only completed by a line carrying settled/budget_total;
          a carryover/unused-only line (funabashi exp prints the
          carryover amount on its own line) must not complete it with
          settled=None.
      SPLIT_GRAND_LABEL - a grand-total label line on the LAST segment
          page whose amounts sit on the next line captures the next
          settled+budget_total line as the printed grand total.
  rejoin_fragmented_amounts : amount glyphs fragmented into multiple
      tokens ('33,55' + ',000', single digits/commas) are re-joined
      per line when the concatenation is a well-formed amount; a lone
      malformed comma token is rewritten as its plain digit string
      (same integer value; commas are grouping only). (toshima, kita)
  expand_context_code_bands : layouts with only 2 depth bands where
      kou rows carry a 2-digit kan+kou context code at the kan band
      and moku rows sit at the second band (toyonaka exp): kou code
      tokens are rewritten to their kou digit and shifted to a new
      middle band, moku lead tokens are shifted to a third band. The
      stock pending mechanism then also assembles multi-line moku
      names (fragments accumulate into the pending row).
Outputs are written only when both kinds validate exactly.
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
import layer2_batch3_run as B3  # noqa: E402

BASE = T2.BASE
WORK4 = os.path.join(BASE, "layer2_batch4_work")
os.makedirs(WORK4, exist_ok=True)
TARGETS = T2.TARGETS

# ---------------------------------------------------------------------------
# parse_single_b4: G.parse_single with two gated branches (B3 technique)
# ---------------------------------------------------------------------------

def _build_parse_single_b4():
    src = inspect.getsource(G.parse_single)
    old = 'if pending is not None and am and not lead and "setsu_amount" not in am:'
    assert old in src, "pending anchor not found"
    src = src.replace(old, 'if pending is not None and am and not lead and "setsu_amount" not in am'
                           ' and (not PENDING_REQUIRES_SETTLED or "settled" in am or "budget_total" in am):')
    gold = """            if nz_text.replace(" ", "") in ("歳入合計", "歳出合計", "合計") and "settled" in am:
                grand_total = am.get("settled")
                continue"""
    assert gold in src, "grand anchor not found"
    gnew = """            if nz_text.replace(" ", "") in ("歳入合計", "歳出合計", "合計"):
                if "settled" in am:
                    grand_total = am.get("settled")
                elif SPLIT_GRAND_LABEL:
                    PENDING_GRAND[0] = (pi == page_idxs[-1])
                continue
            if SPLIT_GRAND_LABEL and PENDING_GRAND[0] and "settled" in am and "budget_total" in am:
                grand_total = am.get("settled")
                PENDING_GRAND[0] = False
                continue"""
    src = src.replace(gold, gnew)
    # hirakata revenue: setsu rows carry no setsu-number column; the
    # number sits on a preceding name-only line ('2.滞納繰越分') and the
    # amount line repeats the name with the settled amounts.
    anchor_sl = '''            if nz_text.replace(" ", "") in ("歳入合計", "歳出合計", "合計"):'''
    assert anchor_sl in src, "setsu-name-lines anchor not found"
    branch_sl = '''            if SETSU_NAME_LINES and pending is None and cur[2] is not None and "settled" in am:
                lead_s = [w for w in ws if tok_no(w) is not None and (cal.name_right is None or w["x0"] < cal.name_right) and (not cal.amount_clusters or w["x1"] < cal.amount_clusters[0] - 60)]
                nm_s2 = nz_text.strip()
                if not lead_s and nm_s2 and nm_s2 not in ("項計", "款計", "項合計", "款合計", "歳入合計", "歳出合計", "合計"):
                    no_s = PENDING_SETSU[0][0] if PENDING_SETSU[0] else len(cur[2]["setsus"]) + 1
                    s = {"no": no_s, "name": (PENDING_SETSU[0][1] if PENDING_SETSU[0] and PENDING_SETSU[0][1] else nm_s2), "page": pno,
                         "budget_yen": am.get("budget_total"), "settled_yen": am.get("settled"),
                         "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                         "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                         "outstanding_yen": am.get("outstanding")}
                    cur[2]["setsus"].append(s)
                    cur_setsu = s
                    PENDING_SETSU[0] = None
                    continue
''' + anchor_sl
    src = src.replace(anchor_sl, branch_sl)
    anchor_frag = '''            frag = re.sub(r"^-\\d+-", "", frag).strip()'''
    assert anchor_frag in src, "frag anchor not found"
    add_frag = '''            if SETSU_NAME_LINES and not am:
                mm = re.match(r"^(\\d{1,2})[.．](.+)$", frag)
                if mm:
                    PENDING_SETSU[0] = (int(mm.group(1)), mm.group(2))
                    continue
''' + anchor_frag
    src = src.replace(anchor_frag, add_frag)
    src = src.replace("def parse_single(", "def parse_single_b4(", 1)
    ns = dict(vars(G))
    ns["PENDING_REQUIRES_SETTLED"] = False
    ns["SPLIT_GRAND_LABEL"] = False
    ns["PENDING_GRAND"] = [False]
    ns["SETSU_NAME_LINES"] = False
    ns["PENDING_SETSU"] = [None]
    exec(compile(src, "parse_single_b4", "exec"), ns)
    return ns


_B4_NS = _build_parse_single_b4()
parse_single_b4 = _B4_NS["parse_single_b4"]


def set_b4_flags(pending_requires_settled=False, split_grand_label=False,
                 setsu_name_lines=False):
    _B4_NS["PENDING_REQUIRES_SETTLED"] = pending_requires_settled
    _B4_NS["SPLIT_GRAND_LABEL"] = split_grand_label
    _B4_NS["PENDING_GRAND"] = [False]
    _B4_NS["SETSU_NAME_LINES"] = setsu_name_lines
    _B4_NS["PENDING_SETSU"] = [None]


# ---------------------------------------------------------------------------
# strip_context_lines_safe
# ---------------------------------------------------------------------------

_PAGENUM = re.compile(r"^[－―-]?\d{1,4}[－―-]?$")


def strip_context_lines_safe(pages):
    out = []
    for words in pages:
        drop_ids = set()
        for ws in G.lines_of(words):
            txt = G.line_text(ws).replace(" ", "")
            if not B3._line_is_amount_free(ws):
                continue
            if txt.startswith(B3._CTX_PREFIX):
                drop_ids.update(id(w) for w in ws)
                continue
            if ws and len(ws) <= 2 and all(
                    _PAGENUM.match(w["text"].replace(" ", "")) or
                    w["text"] in ("－", "―", "-") for w in ws):
                drop_ids.update(id(w) for w in ws)
        out.append([w for w in words if id(w) not in drop_ids])
    return out


# ---------------------------------------------------------------------------
# depth bands from amount-free name lines (funabashi exp)
# ---------------------------------------------------------------------------

def depth_bands_from_name_lines(pages, idxs, cal):
    if not cal.amount_clusters:
        return []
    first = cal.amount_clusters[0]
    xs = []
    for pi in idxs:
        for ws in G.lines_of(pages[pi]):
            if any(G.is_num(w["text"]) and cal.role_of(w["x1"]) for w in ws):
                continue
            lead = [w for w in ws if G.tok_no(w) is not None and w["x1"] < first - 60]
            names = [w for w in ws if not G.is_num(w["text"]) and G.tok_no(w) is None]
            if lead and names:
                xs.append(lead[0]["x0"])
    bands = [b for b in G.cluster(xs, 6) if len(b) >= 3]
    return [sum(b) / len(b) for b in bands][:3]


# ---------------------------------------------------------------------------
# split_mixed_lines (funabashi exp, merge_y pages, parse pass only)
# ---------------------------------------------------------------------------

def split_mixed_lines(pages, cal, dy=6.0):
    out = []
    for words in pages:
        by_id = {id(w): dict(w) for w in words}
        for ws in G.lines_of(words):
            if not cal.setsu_no_band:
                continue
            lead = [w for w in ws if G.tok_no(w) is not None
                    and w["x0"] < cal.setsu_no_band[0] - 100
                    and G.depth_of(cal, w["x0"]) is not None]
            if not lead:
                continue
            nums = [w for w in ws if G.is_num(w["text"])]
            right_nums = [w for w in nums if w["x0"] >= cal.setsu_no_band[0]]
            left_nums = [w for w in nums if w["x0"] < cal.setsu_no_band[0]
                         and w is not lead[0]]
            if right_nums and not left_nums:
                for w in ws:
                    if w["x0"] >= cal.setsu_no_band[0]:
                        by_id[id(w)]["y0"] += dy
                        by_id[id(w)]["y1"] += dy
        out.append(list(by_id.values()))
    return out


# ---------------------------------------------------------------------------
# rejoin_fragmented_amounts (toshima / kita)
# ---------------------------------------------------------------------------

_FRAG = re.compile(r"^△?-?[0-9][0-9,]*$|^[0-9,]*,[0-9,]*$|^-$")


def _frag(t):
    return bool(_FRAG.match(t)) and (any(c.isdigit() for c in t) or t.strip(",") == "")


def rejoin_fragmented_amounts(pages, max_gap=6.0):
    out = []
    for words in pages:
        merged = {}
        consumed = set()
        for ws in G.lines_of(words):
            i = 0
            while i < len(ws):
                if not _frag(ws[i]["text"]):
                    i += 1
                    continue
                run = [ws[i]]
                j = i + 1
                while j < len(ws) and _frag(ws[j]["text"]) \
                        and ws[j]["x0"] - run[-1]["x1"] <= max_gap:
                    run.append(ws[j])
                    j += 1
                joined = "".join(w["text"] for w in run)
                digits = joined.replace(",", "").replace("△", "").replace("-", "")
                ok = len(run) >= 2 and digits.isdigit() and len(digits) >= 4 \
                    and ("," in joined or len(digits) >= 6)
                if ok:
                    text = joined if G.NUM.match(joined) else \
                        ("△" if joined.startswith("△") else "") + digits
                    merged[id(run[0])] = {**run[0], "x1": run[-1]["x1"], "text": text}
                    consumed.update(id(w) for w in run[1:])
                i = j
        nw = []
        for w in words:
            if id(w) in consumed:
                continue
            if id(w) in merged:
                nw.append(merged[id(w)])
                continue
            t = w["text"]
            if "," in t and not G.NUM.match(t) and _frag(t):
                digits = t.replace(",", "").replace("△", "").replace("-", "")
                if digits.isdigit() and len(digits) >= 4:
                    nw.append({**w, "text": ("△" if t.startswith("△") else "") + digits})
                    continue
            nw.append(w)
        out.append(nw)
    return out


# ---------------------------------------------------------------------------
# expand_context_code_bands (toyonaka exp)
# ---------------------------------------------------------------------------

def expand_context_code_bands(pages, band0, band1, kou_shift=12.0, moku_shift=24.0):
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
            t = lead["text"].rstrip(".．")
            if abs(lead["x0"] - band0) <= 6 and re.fullmatch(r"\d{2}", t):
                by_id[id(lead)]["text"] = t[-1]
                by_id[id(lead)]["x0"] = lead["x0"] + kou_shift
                by_id[id(lead)]["x1"] = lead["x1"] + kou_shift
            elif abs(lead["x0"] - band1) <= 6 and re.fullmatch(r"\d{1,2}", t):
                by_id[id(lead)]["x0"] = lead["x0"] + moku_shift
                by_id[id(lead)]["x1"] = lead["x1"] + moku_shift
        out.append(list(by_id.values()))
    return out


# ---------------------------------------------------------------------------
# kind runner with batch-4 options. pages_by_kind allows a per-kind
# transformed page set. Returns (result, rec_kans, printed).
# ---------------------------------------------------------------------------

def run_kinds_b4(slug, tgt, pages_by_kind, seg, kinds_opts=None):
    kinds_opts = kinds_opts or {}
    result = {"slug": slug, "municipality": tgt["municipality"],
              "segment_pages": {k: [i + 1 for i in v] for k, v in seg.items()},
              "kinds": {}}
    rec_kans, printed = {}, {}
    for kind in ("rev", "exp"):
        opts = kinds_opts.get(kind, {})
        idxs = seg[kind]
        if not idxs:
            result["kinds"][kind] = {"error": "no general-account detail pages detected"}
            continue
        pages = pages_by_kind[kind]
        cal, centers = G.calibrate(pages, idxs, kind)
        G.analyze_rows(pages, idxs, kind, cal)
        if opts.get("depth_from_name_lines") and not cal.depth_bands:
            cal.depth_bands = depth_bands_from_name_lines(pages, idxs, cal)
        parse_pages = B3.strip_top_headers(pages, cal) \
            if opts.get("strip_top_headers", True) else pages
        if opts.get("split_mixed_lines"):
            parse_pages = split_mixed_lines(parse_pages, cal)
        set_b4_flags(pending_requires_settled=opts.get("pending_requires_settled", False),
                     split_grand_label=opts.get("split_grand_label", False),
                     setsu_name_lines=opts.get("setsu_name_lines", False))
        probs = []
        kans, grand = parse_single_b4(parse_pages, idxs, kind, cal, probs)
        set_b4_flags()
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


def finish(slug, tgt, files, src_docs, result, rec_kans, printed, method):
    if result.get("ok"):
        outp = T2.write_outputs(slug, tgt, files, src_docs, rec_kans, printed, method)
        result["outputs"] = [os.path.relpath(outp, BASE)]
    return result


# ---------------------------------------------------------------------------
# Work A: funabashi
# ---------------------------------------------------------------------------

def run_funabashi(files):
    slug = "funabashi"
    tgt = TARGETS[slug]
    pages, src_docs, _w = T2.load_pages(slug, files, "bbox", False)
    start, end = T2.general_range(pages)
    if start is None:
        start, end = 0, len(pages)
    merged = B3.merge_pages(pages[start:end], 700.0)
    merged = strip_context_lines_safe(merged)
    seg = T2.segment_virtual(merged, lo=0, hi=len(merged))
    seg["exp"] = [i for i in seg["exp"] if i not in (3, 4)]  # summary pp.4-5
    method = ("pdftotext -bbox word coordinates; merge_y spread mode + batch-4 options "
              "(exclude_segment_pages for exp summary merged pp.4-5, "
              "strip_context_lines_safe, depth_bands_from_name_lines + split_mixed_lines "
              "+ pending_requires_settled + split_grand_label for exp); generalized "
              "adapter src/layer2_general.py, driver src/layer2_batch4_ab_run.py")
    opts = {"rev": {},
            "exp": {"depth_from_name_lines": True, "split_mixed_lines": True,
                    "pending_requires_settled": True, "split_grand_label": True}}
    result, rec_kans, printed = run_kinds_b4(
        slug, tgt, {"rev": merged, "exp": merged}, seg, opts)
    result["general_range_original_pages"] = [start + 1, end]
    result["merged_page_count"] = len(merged)
    result["mode"] = "merge_y_b4_funabashi"
    return finish(slug, tgt, files, src_docs, result, rec_kans, printed, method)


# ---------------------------------------------------------------------------
# Work B runners
# ---------------------------------------------------------------------------

def run_range_single_b4(slug, files, extractor="bbox", rejoin=False,
                        indent_depth=False, split_numbers=False, kinds_opts=None):
    tgt = TARGETS[slug]
    pages, src_docs, _w = T2.load_pages(slug, files, extractor, split_numbers)
    if rejoin:
        pages = rejoin_fragmented_amounts(pages)
    if indent_depth:
        pages = T2.indent_depth_transform(pages)
    start, end = T2.general_range(pages)
    if start is None:
        return {"slug": slug, "municipality": tgt["municipality"], "ok": False,
                "error": "general-account range not found", "kinds": {}}
    seg = T2.segment_virtual(pages, lo=start, hi=end)
    pages = strip_context_lines_safe(pages)
    method = (f"{extractor} words; batch-4 range_single"
              + (", rejoin_fragmented_amounts" if rejoin else "")
              + (", indent_depth" if indent_depth else "")
              + "; generalized adapter src/layer2_general.py, "
              "driver src/layer2_batch4_ab_run.py")
    result, rec_kans, printed = run_kinds_b4(
        slug, tgt, {"rev": pages, "exp": pages}, seg, kinds_opts)
    result["general_range_original_pages"] = [start + 1, end]
    result["mode"] = "range_single_b4"
    return finish(slug, tgt, files, src_docs, result, rec_kans, printed, method)


def run_single_b4(slug, files, extractor="plumber", split_numbers=True,
                  kinds_opts=None, context_code_kinds=()):
    import layer2_batch2_run as B2
    tgt = TARGETS[slug]
    pages, src_docs, _w = T2.load_pages(slug, files, extractor, split_numbers)
    seg = B2.segment_general(pages)
    pages_by_kind = {"rev": pages, "exp": pages}
    applied = []
    for kind in context_code_kinds:
        idxs = seg[kind]
        if not idxs:
            continue
        cal0, _c = G.calibrate(pages, idxs, kind)
        G.analyze_rows(pages, idxs, kind, cal0)
        if len(cal0.depth_bands) >= 2:
            pages_by_kind[kind] = expand_context_code_bands(
                pages, cal0.depth_bands[0], cal0.depth_bands[1])
            applied.append(kind)
    method = (f"{extractor} words; batch-4 single mode"
              + (", expand_context_code_bands for " + "/".join(applied) if applied else "")
              + "; generalized adapter src/layer2_general.py, "
              "driver src/layer2_batch4_ab_run.py")
    result, rec_kans, printed = run_kinds_b4(slug, tgt, pages_by_kind, seg, kinds_opts)
    result["mode"] = "single_b4"
    return finish(slug, tgt, files, src_docs, result, rec_kans, printed, method)


if __name__ == "__main__":
    jobs = json.load(open(sys.argv[1], encoding="utf-8"))
    results = []
    for job in jobs:
        slug = job["slug"]
        tgt = TARGETS[slug]
        files = [d for d in tgt["documents"] if d.get("local_file")]
        if job.get("roles"):
            files = [d for d in files if d["role"] in job["roles"]]
        mode = job.get("mode", "range_single_b4")
        if mode == "funabashi":
            r = run_funabashi(files)
        elif mode == "range_single_b4":
            r = run_range_single_b4(
                slug, files, extractor=job.get("extractor", "bbox"),
                rejoin=job.get("rejoin", False),
                indent_depth=job.get("indent_depth", False),
                split_numbers=job.get("split_numbers", False),
                kinds_opts=job.get("kinds_opts"))
        elif mode == "single_b4":
            r = run_single_b4(
                slug, files, extractor=job.get("extractor", "plumber"),
                split_numbers=job.get("split_numbers", True),
                kinds_opts=job.get("kinds_opts"),
                context_code_kinds=tuple(job.get("context_code_kinds", ())))
        else:
            raise SystemExit(f"unknown mode {mode}")
        r["job"] = job
        results.append(r)
        print(slug, mode, "ok=", r.get("ok"),
              {k: (v.get("validation", {}).get("ok"), v.get("validation", {}).get("stats"),
                   v.get("validation", {}).get("setsu_coverage_pct"),
                   v.get("validation", {}).get("mismatch_count")) if "validation" in v else v
               for k, v in r.get("kinds", {}).items()}, flush=True)
    out = os.path.join(WORK4, "batch4_ab_run_results.json")
    prev = []
    if os.path.exists(out):
        prev = json.load(open(out, encoding="utf-8"))
    prev = [p for p in prev if p["slug"] not in {r["slug"] for r in results}] + results
    json.dump(prev, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
