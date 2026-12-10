#!/usr/bin/env python3
# Routine (established 2026-12-10): Layer 1 JSON -> Parquet conversion.
"""Convert Layer 1 (settlement-card) JSON to Parquet, one fiscal year.

Layout per the sorting rules (municipality is the unit, prefecture is an
attribute): layer1_parquet/FY<year>/ holds
  FY<year>-layer1-bodies.parquet   one row per record (identity +
                                   provenance: source file, record SHA256)
  FY<year>-layer1-columns.parquet  field dictionary of the cells
  FY<year>-layer1-cells.parquet    every other field, losslessly
                                   flattened (see parquet_common)
  index/                           body index, meta and stage-1/2 results

Scalars and nested breakdowns (expenditure_by_nature / _by_purpose,
validation, supplement_sources, population_sources, ...) all become
cells with dotted field paths and per-cell type tags, so int/float/bool
and present-null vs absent survive exactly.

Stage 1 (in the conversion pass): record counts, duplicate codes, code
format, the validation census (pass / fail / unverified as recorded in
the source), value-type census.
Stage 2: every record is reconstructed from the written Parquet and
strictly deep-compared against the source JSON (all cells, types
included). The source JSON is never modified.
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

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BODY_KEYS = ("municipality_code", "prefecture", "area", "fiscal_year")

bodies_schema = pa.schema([
    ("municipality_code", pa.string()), ("prefecture", pa.string()),
    ("area", pa.string()), ("fiscal_year", pa.int32()),
    ("source_file", pa.string()), ("record_sha256", pa.string()),
    ("n_cells", pa.int64()),
])
cells_schema = pa.schema([
    ("municipality_code", pa.string()), ("field_path", pa.string()),
    ("value_type", pa.string()), ("value_int", pa.int64()),
    ("value_float", pa.float64()), ("value_text", pa.string()),
    ("value_bool", pa.bool_()),
])
columns_schema = pa.schema([
    ("field_path", pa.string()), ("n_present", pa.int64()),
    ("n_null", pa.int64()), ("value_types", pa.string()),
])


def validation_state(rec):
    v = rec.get("validation") or {}
    vals = list(v.values())
    if any(x is False for x in vals):
        return "fail"
    if any(x is None for x in vals):
        return "unverified"
    return "pass"


def cell_row(code, path, tag, value):
    return {"municipality_code": code, "field_path": path,
            "value_type": tag,
            "value_int": value if tag == "int" else None,
            "value_float": value if tag == "float" else None,
            "value_text": value if tag == "str" else None,
            "value_bool": value if tag == "bool" else None}


def convert_year(year):
    files = sorted(glob.glob(os.path.join(ROOT, "data",
                                           f"FY{year}-settlement_*.json")))
    if not files:
        raise SystemExit(f"no Layer 1 files for FY{year}")
    outdir = os.path.join(ROOT, "layer1_parquet", f"FY{year}")
    idxdir = os.path.join(outdir, "index")
    os.makedirs(idxdir, exist_ok=True)
    tag = f"FY{year}-layer1"
    result = {"year": year, "started": datetime.datetime.now().isoformat(),
              "source_files": [os.path.basename(f) for f in files]}
    t0 = time.time()

    # ---------- stage 1 + conversion ----------
    bodies, cells, index = [], [], []
    census_val = collections.Counter()
    census_type = collections.Counter()
    colstats = {}
    codes = []
    file_shas = {}
    src_size = 0
    for path in files:
        file_shas[os.path.basename(path)] = pc.sha256_file(path)
        src_size += os.path.getsize(path)
        with open(path, encoding="utf-8") as f:
            records = json.load(f)
        for rec in records:
            code = rec["municipality_code"]
            codes.append(code)
            census_val[validation_state(rec)] += 1
            rest = {k: v for k, v in rec.items() if k not in BODY_KEYS}
            flat = []
            pc.flatten(rest, "", flat)
            for p, t, v in flat:
                census_type[t] += 1
                cells.append(cell_row(code, p, t, v))
                st = colstats.setdefault(p, {"n": 0, "null": 0, "types": set()})
                st["n"] += 1
                st["null"] += (t == "null")
                st["types"].add(t)
            sha = pc.canonical_sha256(rec)
            bodies.append({"municipality_code": code,
                           "prefecture": rec["prefecture"],
                           "area": rec["area"],
                           "fiscal_year": rec["fiscal_year"],
                           "source_file": os.path.basename(path),
                           "record_sha256": sha,
                           "n_cells": len(flat)})
            index.append({"municipality_code": code,
                          "prefecture": rec["prefecture"],
                          "area": rec["area"],
                          "source_file": os.path.basename(path),
                          "record_sha256": sha, "n_cells": len(flat)})
    dup = len(codes) - len(set(codes))
    result["stage1_internal"] = {
        "records": len(bodies), "duplicate_codes": dup,
        "codes_all_str_len6": all(isinstance(c, str) and len(c) == 6
                                  for c in codes),
        "validation_census": dict(census_val),
        "value_type_census": dict(census_type),
        "cells_total": len(cells),
        "distinct_field_paths": len(colstats),
    }
    result["source_size_bytes"] = src_size
    result["source_sha256"] = file_shas

    bodies.sort(key=lambda b: b["municipality_code"])
    index.sort(key=lambda b: b["municipality_code"])
    cells.sort(key=lambda c: (c["municipality_code"], c["field_path"]))
    columns = [{"field_path": p, "n_present": s["n"], "n_null": s["null"],
                "value_types": ",".join(sorted(s["types"]))}
               for p, s in sorted(colstats.items())]

    sizes = {}
    for name, rows, schema in (("bodies", bodies, bodies_schema),
                               ("columns", columns, columns_schema),
                               ("cells", cells, cells_schema)):
        p = os.path.join(outdir, f"{tag}-{name}.parquet")
        tbl = pa.table({k: [r[k] for r in rows] for k in schema.names},
                       schema=schema)
        pq.write_table(tbl, p, compression="zstd", use_dictionary=True)
        sizes[os.path.basename(p)] = os.path.getsize(p)
    result["parquet_sizes"] = sizes

    # ---------- stage 2: reconstruct + strict compare ----------
    bt = pq.read_table(os.path.join(outdir, f"{tag}-bodies.parquet")).to_pylist()
    ct = pq.read_table(os.path.join(outdir, f"{tag}-cells.parquet")).to_pylist()
    by_code = collections.defaultdict(list)
    for r in ct:
        val = {"int": r["value_int"], "float": r["value_float"],
               "str": r["value_text"], "bool": r["value_bool"],
               "null": None, "empty_dict": None,
               "empty_list": None}[r["value_type"]]
        by_code[r["municipality_code"]].append(
            (r["field_path"], r["value_type"], val))
    originals = {}
    for path in files:
        with open(path, encoding="utf-8") as f:
            for rec in json.load(f):
                originals[rec["municipality_code"]] = rec
    total_leaves = 0
    mismatches = []
    census_val2 = collections.Counter()
    for b in bt:
        code = b["municipality_code"]
        rebuilt = {"municipality_code": code, "prefecture": b["prefecture"],
                   "area": b["area"], "fiscal_year": b["fiscal_year"]}
        rebuilt.update(pc.unflatten(by_code[code]))
        counter = [0]
        pc.deep_compare(originals[code], rebuilt, mismatches=mismatches,
                        counter=counter)
        total_leaves += counter[0]
        census_val2[validation_state(rebuilt)] += 1
        if pc.canonical_sha256(rebuilt) != b["record_sha256"]:
            mismatches.append({"path": code, "kind": "record_sha256"})
    result["stage2_parquet_vs_json"] = {
        "records_compared": len(bt), "cells_compared": total_leaves,
        "mismatches": len(mismatches), "mismatch_samples": mismatches[:20],
        "validation_census_after": dict(census_val2),
        "validation_census_preserved": dict(census_val2) == dict(census_val),
    }
    result["convert_seconds"] = round(time.time() - t0, 2)

    with open(os.path.join(idxdir, f"{tag}-index.json"), "w",
              encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    meta = {"dataset": f"layer1 FY{year} (settlement cards)",
            "source_files": result["source_files"],
            "source_size_bytes": src_size, "source_sha256": file_shas,
            "fiscal_year": year, "bodies": len(bodies),
            "cells_total": len(cells),
            "validation_census": dict(census_val),
            "layout_note": "Per SORTING_RULES: municipality is the unit; "
                           "prefecture is a column attribute, not a folder."}
    with open(os.path.join(idxdir, f"{tag}-meta.json"), "w",
              encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    with open(os.path.join(idxdir, f"{tag}-result.json"), "w",
              encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    log = os.path.join(ROOT, "layer1_parquet", "CONVERSION_LOG.md")
    s1, s2 = result["stage1_internal"], result["stage2_parquet_vs_json"]
    with open(log, "a", encoding="utf-8") as f:
        if os.path.getsize(log) == 0:
            f.write("# Layer 1 Parquet conversion log\n\n")
        f.write(f"## FY{year} — {result['started']}\n\n"
                f"- Source: {len(files)} files, {src_size:,} bytes "
                f"(data/FY{year}-settlement_*.json), never modified.\n"
                f"- Stage 1: records {s1['records']}, duplicate codes "
                f"{s1['duplicate_codes']}, codes all 6-digit strings: "
                f"{s1['codes_all_str_len6']}; validation census "
                f"{s1['validation_census']}; cells {s1['cells_total']}, "
                f"distinct field paths {s1['distinct_field_paths']}; "
                f"value types {s1['value_type_census']}.\n"
                f"- Parquet: {sizes}.\n"
                f"- Stage 2: records compared {s2['records_compared']}, "
                f"cells compared {s2['cells_compared']}, mismatches "
                f"{s2['mismatches']}; validation census preserved: "
                f"{s2['validation_census_preserved']}.\n\n")
    print(json.dumps({"year": year, "records": len(bodies),
                      "cells": len(cells),
                      "mismatches": s2["mismatches"],
                      "validation": dict(census_val)}, ensure_ascii=False))
    return result


def main():
    years = [int(x) for x in sys.argv[1:]] or [2020, 2021, 2022, 2023, 2024]
    for y in years:
        convert_year(y)


if __name__ == "__main__":
    main()
