#!/usr/bin/env python3
# Routine (established 2026-12-10): Layer 2 JSON -> Parquet conversion.
"""Convert Layer 2 (settlement-book, section level) JSON to Parquet.

Layout: layer2_parquet/FY<year>/ holds
  FY<year>-layer2-bodies.parquet           one row per municipality
  FY<year>-layer2-nodes.parquet            the kan/kou/moku/setsu trees
                                           of expenditure and revenue,
                                           one row per node, with the
                                           node's index path so the
                                           trees rebuild exactly
  FY<year>-layer2-cells.parquet            everything else in the data
                                           documents (source,
                                           printed_totals, parse_problems,
                                           parse_problems_summary),
                                           losslessly flattened
  FY<year>-layer2-validation-bodies.parquet
                                           body table of the
                                           *_validation.json documents
                                           (their cells live in
                                           cells.parquet, doc_kind=
                                           'validation')
  FY<year>-layer2-columns.parquet          field dictionary of the cells
  index/                                   body index, meta, results

Node key sets were uniform across the original 14 bodies (verified by survey);
kan/kou carry (no, name); moku/setsu carry (no, name, page) plus the
side's amount fields, whose values may be null. The converter asserts
this and records any deviation instead of dropping fields.

Stage 1: node counts per level/side, cross-checked against the counts
recorded in each body's validation document; expenditure moku sums
against the validation grand totals; parse-problem totals against
parse_problems_summary; validation result census. (The revenue cross-check
compares moku assessed sums; two bodies' validation totals are on
the collected basis instead — both sums recorded, neither corrected;
see the stage-1 result's revenue_tree_sum_note.)
Stage 2: every document (data and validation) is reconstructed from
the written Parquet and strictly deep-compared against the source JSON
(all cells, types included). Sources are never modified.
"""
import collections
import datetime
import glob
import json
import os
import sys
import time

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parquet_common as pc

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
AMOUNTS = ("budget_yen", "spent_yen", "carryover_yen", "unused_yen",
           "assessed_yen", "collected_yen", "written_off_yen",
           "outstanding_yen")
SIDE_AMOUNTS = {"expenditure": ("budget_yen", "spent_yen", "carryover_yen",
                                "unused_yen"),
                "revenue": ("budget_yen", "assessed_yen", "collected_yen",
                            "written_off_yen", "outstanding_yen")}
CHILD = {"kan": "kous", "kou": "mokus", "moku": "setsus"}
NEXT = {"kan": "kou", "kou": "moku", "moku": "setsu"}
DATA_BODY_KEYS = ("municipality", "municipality_code", "prefecture",
                  "fiscal_year", "account", "unit")
VAL_BODY_KEYS = DATA_BODY_KEYS + ("schema_version", "result")

bodies_schema = pa.schema([
    ("municipality_code", pa.string()), ("municipality", pa.string()),
    ("prefecture", pa.string()), ("fiscal_year", pa.int32()),
    ("account", pa.string()), ("unit", pa.string()),
    ("slug", pa.string()), ("source_file", pa.string()),
    ("record_sha256", pa.string()), ("n_nodes", pa.int64()),
    ("n_cells", pa.int64()),
])
nodes_schema = pa.schema(
    [("municipality_code", pa.string()), ("side", pa.string()),
     ("level", pa.string()), ("path", pa.string()),
     ("no", pa.int64()), ("name", pa.string()), ("page", pa.int64())] +
    [(a, pa.int64()) for a in AMOUNTS])
cells_schema = pa.schema([
    ("municipality_code", pa.string()), ("doc_kind", pa.string()),
    ("field_path", pa.string()), ("value_type", pa.string()),
    ("value_int", pa.int64()), ("value_float", pa.float64()),
    ("value_text", pa.string()), ("value_bool", pa.bool_()),
])
val_bodies_schema = pa.schema([
    ("municipality_code", pa.string()), ("municipality", pa.string()),
    ("prefecture", pa.string()), ("fiscal_year", pa.int32()),
    ("account", pa.string()), ("unit", pa.string()),
    ("schema_version", pa.string()), ("result", pa.string()),
    ("slug", pa.string()), ("source_file", pa.string()),
    ("record_sha256", pa.string()), ("n_cells", pa.int64()),
])
columns_schema = pa.schema([
    ("doc_kind", pa.string()), ("field_path", pa.string()),
    ("n_present", pa.int64()), ("n_null", pa.int64()),
    ("value_types", pa.string()),
])


def cell_row(code, kind, path, tag, value):
    return {"municipality_code": code, "doc_kind": kind,
            "field_path": path, "value_type": tag,
            "value_int": value if tag == "int" else None,
            "value_float": value if tag == "float" else None,
            "value_text": value if tag == "str" else None,
            "value_bool": value if tag == "bool" else None}


def walk_tree(nodes, side, code, level, prefix, out, problems, extras):
    for i, n in enumerate(nodes):
        path = f"{prefix}/{i}" if prefix else str(i)
        expected = {"no", "name"}
        if level in ("moku", "setsu"):
            expected |= {"page"} | set(SIDE_AMOUNTS[side])
        if level in CHILD:
            expected.add(CHILD[level])
        if set(n.keys()) != expected:
            problems.append(f"node key set deviation {code} {side} "
                            f"{level} {path}: {sorted(n.keys())}")
            # Keys beyond the uniform set (e.g. amounts/page on kan/kou
            # nodes in some bodies) are preserved losslessly in
            # cells.parquet under node_extra (2026-12-11, 114-body run).
            for k in sorted(set(n.keys()) - expected):
                extras.append((side, path, k, n[k]))
        page = n.get("page")
        if page is not None and not isinstance(page, int):
            # Takarazuka prints page as "volume:page" strings; keep the
            # original losslessly in node_extra, page column null
            # (2026-12-16, 173-body run).
            extras.append((side, path, "page", page))
            page = None
        row = {"municipality_code": code, "side": side, "level": level,
               "path": path, "no": n["no"], "name": n["name"],
               "page": page}
        for a in AMOUNTS:
            row[a] = n.get(a) if level in ("moku", "setsu") else None
        out.append(row)
        if level in CHILD:
            walk_tree(n[CHILD[level]], side, code, NEXT[level], path,
                      out, problems, extras)


def build_tree(rows):
    """Rebuild the expenditure/revenue node lists from node rows.
    Index paths are per side (both sides have a path '0'), so the
    child maps are built separately for each side."""
    sides = {}
    for side in ("expenditure", "revenue"):
        srows = [r for r in rows if r["side"] == side]
        by_path = {r["path"]: r for r in srows}
        children = collections.defaultdict(list)
        for r in srows:
            parent = r["path"].rsplit("/", 1)[0] if "/" in r["path"] else ""
            children[parent].append(r["path"])
        for k in children:
            children[k].sort(key=lambda p: int(p.rsplit("/", 1)[-1]))

        def build(parent, level):
            out = []
            for p in children.get(parent, []):
                r = by_path[p]
                node = {"no": r["no"], "name": r["name"]}
                if level in ("moku", "setsu"):
                    node["page"] = r["page"]
                    for a in SIDE_AMOUNTS[side]:
                        node[a] = r[a]
                if level in CHILD:
                    node[CHILD[level]] = build(p, NEXT[level])
                out.append(node)
            return out

        sides[side] = build("", "kan")
    return sides


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2024
    data_files = sorted(f for f in glob.glob(
        os.path.join(ROOT, "layer2", f"FY{year}-layer2_*.json"))
        if "_validation" not in os.path.basename(f))
    outdir = os.path.join(ROOT, "layer2_parquet", f"FY{year}")
    idxdir = os.path.join(outdir, "index")
    os.makedirs(idxdir, exist_ok=True)
    tag = f"FY{year}-layer2"
    result = {"year": year, "started": datetime.datetime.now().isoformat()}
    t0 = time.time()

    # ---------- stage 1 + conversion ----------
    bodies, nodes, cells, val_bodies = [], [], [], []
    index = []
    problems = []
    colstats = {}
    census_type = collections.Counter()
    node_counts = collections.Counter()
    val_results = collections.Counter()
    crosschecks = []
    src_size = 0
    file_shas = {}

    def add_cells(code, kind, rest):
        flat = []
        pc.flatten(rest, "", flat)
        for p, t, v in flat:
            census_type[t] += 1
            cells.append(cell_row(code, kind, p, t, v))
            st = colstats.setdefault((kind, p),
                                     {"n": 0, "null": 0, "types": set()})
            st["n"] += 1
            st["null"] += (t == "null")
            st["types"].add(t)
        return len(flat)

    for path in data_files:
        base = os.path.basename(path)
        slug = base[len(f"FY{year}-layer2_"):-len(".json")]
        file_shas[base] = pc.sha256_file(path)
        src_size += os.path.getsize(path)
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        code = doc["municipality_code"]
        vpath = os.path.join(ROOT, "layer2",
                             f"FY{year}-layer2_{slug}_validation.json")
        with open(vpath, encoding="utf-8") as f:
            vdoc = json.load(f)
        file_shas[os.path.basename(vpath)] = pc.sha256_file(vpath)
        src_size += os.path.getsize(vpath)

        n_before = len(nodes)
        extras = []
        for side in ("expenditure", "revenue"):
            walk_tree(doc[side], side, code, "kan", "", nodes, problems,
                      extras)
        for r in nodes[n_before:]:
            node_counts[(r["side"], r["level"])] += 1

        # cross-checks against the validation document (stage 1)
        cc = {"slug": slug}
        for side in ("expenditure", "revenue"):
            want = vdoc["checks"][side]["counts"]
            got = collections.Counter(
                r["level"] for r in nodes[n_before:] if r["side"] == side)
            cc[f"{side}_counts_match"] = all(
                got[lvl] == want[lvl] for lvl in
                ("kan", "kou", "moku", "setsu"))
            amt = "spent_yen" if side == "expenditure" else "assessed_yen"
            moku_sum = sum(r[amt] or 0 for r in nodes[n_before:]
                           if r["side"] == side and r["level"] == "moku")
            cc[f"{side}_moku_sum"] = moku_sum
            cc[f"{side}_validation_parsed_sum"] = \
                vdoc["checks"][side]["grand_total"]["parsed_sum_yen"]
            cc[f"{side}_sum_match"] = (
                moku_sum == cc[f"{side}_validation_parsed_sum"])
            if side == "revenue":
                cc["revenue_moku_collected_sum"] = sum(
                    r["collected_yen"] or 0 for r in nodes[n_before:]
                    if r["side"] == side and r["level"] == "moku")
        # The validation documents' revenue parsed_sum is on the
        # assessed_yen (chotei) basis for 112 of 114 bodies, so the
        # revenue cross-check compares moku assessed_yen sums (fixed
        # 2026-12-16; it previously compared collected_yen, producing
        # a false mismatch for 111 bodies). Shizuoka and Sagamihara
        # are the exceptions: their validation parsed_sum is on the
        # collected_yen basis and equals their moku collected sum.
        # Both sums are recorded per body; neither is corrected.
        cc["revenue_tree_sum_matches_validation"] = cc["revenue_sum_match"]
        gt = vdoc["checks"]["revenue"]["grand_total"]
        # Akashi prints no revenue grand total (printed_total_yen
        # null); record not-applicable instead of a false mismatch
        # (2026-12-16, 173-body run).
        cc["revenue_validation_vs_printed_match"] = (
            None if gt["printed_total_yen"] is None
            else gt["parsed_sum_yen"] == gt["printed_total_yen"])
        cc["printed_totals_present"] = "printed_totals" in doc
        if "revenue_grand_total_yen" in doc.get("printed_totals", {}):
            cc["revenue_validation_vs_printed_match"] = (
                cc["revenue_validation_vs_printed_match"] and
                gt["printed_total_yen"] ==
                doc["printed_totals"]["revenue_grand_total_yen"])
        # parse_problems is normally {expenditure: [...], revenue: [...]};
        # a few bodies carry a plain list (empty). Record the shape and
        # count either way instead of stopping (2026-12-11, 114-body run).
        # 3 bodies (higashihiroshima, obihiro, tottori) carry no
        # parse_problems / printed_totals keys; record absence instead
        # of stopping (2026-12-16, 173-body run).
        pp = doc.get("parse_problems", [])
        cc["parse_problems_shape"] = (
            "dict" if isinstance(pp, dict)
            else "absent" if "parse_problems" not in doc
            else type(pp).__name__)
        pp_total = (sum(len(pp[s]) for s in ("expenditure", "revenue"))
                    if isinstance(pp, dict) else len(pp))
        cc["parse_problems_summary_present"] = "parse_problems_summary" in doc
        # Summary shapes: original {"total": {"total": N}} and, from the
        # 2026-12-23 OCR-pool bodies, per-side {type: count} dicts with a
        # note (edogawa's per-side values are prose strings, so its total
        # is not machine-readable and is recorded as None, not guessed).
        def summary_total(s):
            if isinstance(s.get("total"), dict) and "total" in s["total"]:
                return s["total"]["total"]
            tot = 0
            for side in ("expenditure", "revenue"):
                v = s.get(side)
                if isinstance(v, dict) and all(
                        isinstance(c, int) for c in v.values()):
                    tot += sum(v.values())
                elif v is None:
                    continue
                else:
                    return None
            return tot
        cc["parse_problems_summary_total"] = (
            summary_total(doc["parse_problems_summary"])
            if cc["parse_problems_summary_present"] else None)
        cc["parse_problems_match"] = (
            pp_total == cc["parse_problems_summary_total"]
            if cc["parse_problems_summary_total"] is not None else None)
        crosschecks.append(cc)

        rest = {k: v for k, v in doc.items()
                if k not in DATA_BODY_KEYS and k not in ("expenditure",
                                                         "revenue")}
        if extras:
            ne = {}
            for side, path, k, v in extras:
                ne.setdefault(side, {}).setdefault(
                    path.replace("/", "_"), {})[k] = v
            rest["node_extra"] = ne
        n_cells = add_cells(code, "data", rest)
        bodies.append({"municipality_code": code,
                       "municipality": doc["municipality"],
                       "prefecture": doc["prefecture"],
                       "fiscal_year": doc["fiscal_year"],
                       "account": doc["account"], "unit": doc["unit"],
                       "slug": slug, "source_file": base,
                       "record_sha256": pc.canonical_sha256(doc),
                       "n_nodes": len(nodes) - n_before,
                       "n_cells": n_cells})
        index.append({"municipality_code": code, "slug": slug,
                      "source_file": base,
                      "record_sha256": bodies[-1]["record_sha256"],
                      "n_nodes": len(nodes) - n_before,
                      "n_cells": n_cells})

        val_results[vdoc["result"]] += 1
        vrest = {k: v for k, v in vdoc.items() if k not in VAL_BODY_KEYS}
        vn = add_cells(code, "validation", vrest)
        val_bodies.append({"municipality_code": code,
                           "municipality": vdoc["municipality"],
                           "prefecture": vdoc["prefecture"],
                           "fiscal_year": vdoc["fiscal_year"],
                           "account": vdoc["account"], "unit": vdoc["unit"],
                           "schema_version": vdoc["schema_version"],
                           "result": vdoc["result"], "slug": slug,
                           "source_file": os.path.basename(vpath),
                           "record_sha256": pc.canonical_sha256(vdoc),
                           "n_cells": vn})

    result["stage1_internal"] = {
        "bodies": len(bodies), "nodes_total": len(nodes),
        "node_counts": {f"{s}/{l}": n for (s, l), n in
                        sorted(node_counts.items())},
        "cells_total": len(cells), "value_type_census": dict(census_type),
        "validation_results": dict(val_results),
        "crosschecks": crosschecks,
        "crosschecks_all_match": all(
            cc["expenditure_counts_match"] and cc["revenue_counts_match"]
            and cc["expenditure_sum_match"]
            and cc["revenue_validation_vs_printed_match"] is not False
            and cc["parse_problems_match"] is not False for cc in crosschecks),
        "revenue_tree_sum_note": "Revenue cross-check compares the JSON "
            "tree's moku assessed_yen sum against the validation "
            "document's parsed_sum_yen: 171 of 173 bodies match "
            "(2026-12-16 run). Shizuoka and Sagamihara do not: their "
            "validation parsed_sum is on the collected_yen basis and "
            "equals their moku collected_yen sum instead. Both sums "
            "are recorded per body in crosschecks; neither is "
            "corrected. (Before 2026-12-16 this check wrongly compared "
            "collected_yen for all bodies, showing a false mismatch "
            "for 111 bodies; the Parquet data was unaffected.)",
        "problems": problems,
    }
    result["source_size_bytes"] = src_size
    result["source_sha256"] = file_shas

    bodies.sort(key=lambda b: b["municipality_code"])
    val_bodies.sort(key=lambda b: b["municipality_code"])
    index.sort(key=lambda b: b["municipality_code"])
    nodes.sort(key=lambda r: (r["municipality_code"], r["side"],
                              [int(x) for x in r["path"].split("/")]))
    cells.sort(key=lambda c: (c["municipality_code"], c["doc_kind"],
                              c["field_path"]))
    columns = [{"doc_kind": k[0], "field_path": k[1],
                "n_present": s["n"], "n_null": s["null"],
                "value_types": ",".join(sorted(s["types"]))}
               for k, s in sorted(colstats.items())]

    sizes = {}
    for name, rows, schema in (("bodies", bodies, bodies_schema),
                               ("nodes", nodes, nodes_schema),
                               ("cells", cells, cells_schema),
                               ("validation-bodies", val_bodies,
                                val_bodies_schema),
                               ("columns", columns, columns_schema)):
        p = os.path.join(outdir, f"{tag}-{name}.parquet")
        tbl = pa.table({k: [r[k] for r in rows] for k in schema.names},
                       schema=schema)
        pq.write_table(tbl, p, compression="zstd", use_dictionary=True)
        sizes[os.path.basename(p)] = os.path.getsize(p)
    # cells.parquet holds both doc kinds, separated by the doc_kind
    # column ('data' | 'validation'); validation-bodies.parquet is the
    # body table for the validation documents.
    result["parquet_sizes"] = sizes

    # ---------- stage 2: reconstruct + strict compare ----------
    def read(name):
        return pq.read_table(os.path.join(outdir, name)).to_pylist()

    bt = read(f"{tag}-bodies.parquet")
    nt = read(f"{tag}-nodes.parquet")
    ct = read(f"{tag}-cells.parquet")
    vbt = read(f"{tag}-validation-bodies.parquet")
    nodes_by_code = collections.defaultdict(list)
    for r in nt:
        nodes_by_code[r["municipality_code"]].append(r)
    cells_by = collections.defaultdict(list)
    for r in ct:
        val = {"int": r["value_int"], "float": r["value_float"],
               "str": r["value_text"], "bool": r["value_bool"],
               "null": None, "empty_dict": None,
               "empty_list": None}[r["value_type"]]
        cells_by[(r["municipality_code"], r["doc_kind"])].append(
            (r["field_path"], r["value_type"], val))

    total_leaves = 0
    mismatches = []
    compared = 0
    for b in bt:
        code = b["municipality_code"]
        with open(os.path.join(ROOT, "layer2", b["source_file"]),
                  encoding="utf-8") as f:
            orig = json.load(f)
        rebuilt = {k: b[k] for k in DATA_BODY_KEYS}
        rebuilt.update(pc.unflatten(cells_by[(code, "data")]))
        rebuilt.update(build_tree(nodes_by_code[code]))
        for side, by_path in rebuilt.pop("node_extra", {}).items():
            for path, kv in by_path.items():
                node_list = rebuilt[side]
                parts = [int(x) for x in path.split("_")]
                for depth, idx in enumerate(parts):
                    node = node_list[idx]
                    if depth < len(parts) - 1:
                        node_list = node[CHILD[("kan", "kou",
                                                "moku")[depth]]]
                node.update(kv)
        counter = [0]
        pc.deep_compare(orig, rebuilt, mismatches=mismatches,
                        counter=counter)
        total_leaves += counter[0]
        compared += 1
        if pc.canonical_sha256(rebuilt) != b["record_sha256"]:
            mismatches.append({"path": code, "kind": "record_sha256"})
    for b in vbt:
        code = b["municipality_code"]
        with open(os.path.join(ROOT, "layer2", b["source_file"]),
                  encoding="utf-8") as f:
            orig = json.load(f)
        rebuilt = {k: b[k] for k in VAL_BODY_KEYS}
        rebuilt.update(pc.unflatten(cells_by[(code, "validation")]))
        counter = [0]
        pc.deep_compare(orig, rebuilt, mismatches=mismatches,
                        counter=counter)
        total_leaves += counter[0]
        compared += 1
        if pc.canonical_sha256(rebuilt) != b["record_sha256"]:
            mismatches.append({"path": code, "kind": "validation_sha256"})
    result["stage2_parquet_vs_json"] = {
        "documents_compared": compared,
        "cells_compared": total_leaves,
        "nodes_compared": len(nt),
        "mismatches": len(mismatches),
        "mismatch_samples": mismatches[:20],
    }
    result["convert_seconds"] = round(time.time() - t0, 2)

    with open(os.path.join(idxdir, f"{tag}-index.json"), "w",
              encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    meta = {"dataset": f"layer2 FY{year} (settlement books, section level)",
            "source_size_bytes": src_size, "source_sha256": file_shas,
            "fiscal_year": year, "bodies": len(bodies),
            "nodes_total": len(nodes), "cells_total": len(cells),
            "validation_results": dict(val_results),
            "layout_note": "Per SORTING_RULES: municipality is the unit; "
                           "prefecture is a column attribute, not a folder."}
    with open(os.path.join(idxdir, f"{tag}-meta.json"), "w",
              encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    with open(os.path.join(idxdir, f"{tag}-result.json"), "w",
              encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    log = os.path.join(ROOT, "layer2_parquet", "CONVERSION_LOG.md")
    s1, s2 = result["stage1_internal"], result["stage2_parquet_vs_json"]
    with open(log, "a", encoding="utf-8") as f:
        if os.path.getsize(log) == 0:
            f.write("# Layer 2 Parquet conversion log\n\n")
        f.write(f"## FY{year} — {result['started']}\n\n"
                f"- Source: {len(data_files)} data + {len(data_files)} "
                f"validation files, {src_size:,} bytes (layer2/), "
                f"never modified.\n"
                f"- Stage 1: bodies {s1['bodies']}, nodes "
                f"{s1['nodes_total']} {s1['node_counts']}, cells "
                f"{s1['cells_total']}; validation results "
                f"{s1['validation_results']}; cross-checks vs validation "
                f"documents all match: {s1['crosschecks_all_match']}; "
                f"problems {s1['problems']}. Revenue cross-check "
                f"(assessed basis) recorded per body; see result "
                f"JSON's revenue_tree_sum_note.\n"
                f"- Parquet: {sizes}.\n"
                f"- Stage 2: documents compared "
                f"{s2['documents_compared']}, cells compared "
                f"{s2['cells_compared']}, nodes compared "
                f"{s2['nodes_compared']}, mismatches "
                f"{s2['mismatches']}.\n\n")
    print(json.dumps({"year": year, "bodies": len(bodies),
                      "nodes": len(nodes), "cells": len(cells),
                      "mismatches": s2["mismatches"],
                      "crosschecks_all_match": s1["crosschecks_all_match"],
                      "problems": problems}, ensure_ascii=False))


if __name__ == "__main__":
    main()
