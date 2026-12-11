#!/usr/bin/env python3
# Routine (established 2026-12-10): Layer 1.5 JSON -> Parquet conversion.
# Canonical copy kept in src/; the format_trial originals were the test versions.
"""Full conversion of one Layer 1.5 JSON file (one year x main|ext) to Parquet.

Per SORTING_RULES_draft.md layout into layer15/FY<year>/.
Stage 1 (internal consistency, computed in the conversion pass) and
Stage 2 (full cell-by-cell Parquet vs JSON comparison) are included.
Stage 3 (joins) is stage3.py. Results -> index/*-result.json + log section
appended to FULL_CONVERSION_LOG.md. Source JSON is never modified.
"""
import ijson, json, hashlib, os, sys, time, datetime
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layer15_parquet_cellmap as cellmap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BATCH = 500_000

bodies_schema = pa.schema([
    ("municipality_code", pa.string()), ("prefecture", pa.string()),
    ("area", pa.string()), ("fiscal_year", pa.int32()),
    ("unit", pa.string()), ("layer1_matched", pa.bool_()),
    ("prefecture_derived", pa.bool_()), ("estat_prefecture_name", pa.string()),
    ("estat_area_name", pa.string()), ("org_type_code", pa.string()),
    ("provenance_json", pa.string()),
    ("n_tables", pa.int32()), ("n_rows", pa.int64()), ("n_cells", pa.int64()),
])
columns_schema = pa.schema([
    ("table_no", pa.string()), ("table_name", pa.string()),
    ("stat_inf_id", pa.string()), ("source_file", pa.string()),
    ("part_seq", pa.int32()), ("column_key", pa.string()),
    ("label", pa.string()), ("purpose", pa.string()), ("sub", pa.string()),
])
cells_schema = pa.schema([
    ("municipality_code", pa.string()), ("table_no", pa.string()),
    ("stat_inf_id", pa.string()), ("row_no", pa.string()),
    ("row_name", pa.string()), ("column_key", pa.string()),
    ("value", pa.int64()),
])


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def stream_records(path, prefix):
    with open(path, "rb") as f:
        yield from ijson.items(f, prefix)


def main():
    year = int(sys.argv[1])
    kind = sys.argv[2]  # main | ext
    src_name = f"FY{year}-layer15{'-ext' if kind == 'ext' else ''}.json"
    src = os.path.join(ROOT, "layer15", src_name)
    legacy = (kind == "main" and year <= 2022)
    fmt = "legacy" if legacy else "parts"
    prefix = "records.item" if legacy else "item"
    tag = f"FY{year}-layer15{'-ext' if kind == 'ext' else ''}"
    outdir = os.path.join(ROOT, "layer15_parquet", f"FY{year}")
    idxdir = os.path.join(outdir, "index")
    os.makedirs(idxdir, exist_ok=True)
    cells_path = os.path.join(outdir, f"{tag}-cells.parquet")
    bodies_path = os.path.join(outdir, f"{tag}-bodies.parquet")
    columns_path = os.path.join(outdir, f"{tag}-columns.parquet")

    t0 = time.time()
    result = {"year": year, "kind": kind, "source_file": f"layer15/{src_name}",
              "format": fmt, "started": datetime.datetime.now().isoformat()}

    # ---------- stage 1 + conversion (single streaming pass) ----------
    src_sha = sha256_file(src)
    bodies, index = [], []
    coldefs = {}          # parts: (tno, sid) -> def ; legacy: (gkey, None) -> def
    inconsistencies = []
    inc_counts = {}
    def note_inc(msg):
        inc_counts[msg.split(" at body")[0]] = inc_counts.get(msg.split(" at body")[0], 0) + 1
        if len(inconsistencies) < 20:
            inconsistencies.append(msg)

    type_census = {}
    tot_rows = tot_cells = tot_parts = 0
    codes_seen = set()
    dup_codes = 0
    codes_sorted = True
    prev_code = None
    first_part_seq = None   # sequence of (tno, sid) of first body (parts format)
    keyset_bad_rows = 0

    writer = pq.ParquetWriter(cells_path, cells_schema, compression="zstd",
                              use_dictionary=True)
    buf = {k: [] for k in cells_schema.names}
    buf_n = 0

    def flush():
        nonlocal buf, buf_n
        if buf_n == 0:
            return
        tbl = pa.table({k: pa.array(buf[k], type=cells_schema.field(k).type)
                        for k in cells_schema.names})
        writer.write_table(tbl)
        buf = {k: [] for k in cells_schema.names}
        buf_n = 0

    for elem in stream_records(src, prefix):
        code = elem["municipality_code"]
        if code in codes_seen:
            dup_codes += 1
        codes_seen.add(code)
        if prev_code is not None and code < prev_code:
            codes_sorted = False
        prev_code = code
        canon = cellmap.canon(elem).encode("utf-8")
        rec_sha = hashlib.sha256(canon).hexdigest()
        b_rows = cellmap.count_rows(elem, fmt)
        b_cells = 0
        if fmt == "parts":
            seq = []
            occ_counts = {}
            for tno, sid, sf, tname, cols, rows in cellmap.iter_parts(elem):
                tot_parts += 1
                # A table can hold several parts from the same source file
                # (same statInfId) with different column definitions, e.g.
                # table 40 installation vs maintenance blocks. The part
                # identity must include the occurrence index within the
                # body, otherwise the later part's column labels are lost.
                occ = occ_counts.get((tno, sid), 0)
                occ_counts[(tno, sid)] = occ + 1
                seq.append((tno, sid, occ))
                key = (tno, sid, occ)
                sig = [(c["key"], c["label"], c["purpose"], c["sub"]) for c in cols]
                if key not in coldefs:
                    pseq = len([k for k in coldefs if k[0] == tno])
                    coldefs[key] = {"table_name": tname, "source_file": sf,
                                    "part_seq": pseq, "columns": sig}
                elif coldefs[key]["columns"] != sig:
                    note_inc(f"columns differ for table {tno} statInfId {sid} at body {code}")
                colkeys = {c[0] for c in coldefs[key]["columns"]}
                for r in rows:
                    if set(r["values"].keys()) != colkeys:
                        keyset_bad_rows += 1
            if first_part_seq is None:
                first_part_seq = seq
            elif seq != first_part_seq:
                note_inc(f"part sequence differs at body {code}")
        else:
            prov = elem.get("provenance") or {}
            for gkey, rows in cellmap.iter_legacy(elem):
                key = (gkey, None)
                if key not in coldefs:
                    tname = None
                    entries = prov.get(gkey) or []
                    if entries and isinstance(entries[0], dict):
                        tname = entries[0].get("table_name")
                    coldefs[key] = {"table_name": tname, "source_file": None,
                                    "part_seq": 0, "columns": []}
                known = {c[0] for c in coldefs[key]["columns"]}
                for _rn, _rname, items in rows:
                    for ck, _v in items:
                        if ck not in known:
                            known.add(ck)
                            coldefs[key]["columns"].append((ck, ck, None, None))
        for cell in cellmap.iter_cells(elem, fmt):
            buf["municipality_code"].append(cell[0])
            buf["table_no"].append(cell[1])
            buf["stat_inf_id"].append(cell[2])
            buf["row_no"].append(cell[3])
            buf["row_name"].append(cell[4])
            buf["column_key"].append(cell[5])
            buf["value"].append(cell[6])
            buf_n += 1
            b_cells += 1
            type_census[type(cell[6]).__name__] = type_census.get(type(cell[6]).__name__, 0) + 1
        if buf_n >= 100_000:
            flush()  # flush only at body boundaries: row groups hug body borders
        tot_rows += b_rows
        tot_cells += b_cells
        bodies.append({
            "municipality_code": code, "prefecture": elem.get("prefecture"),
            "area": elem.get("area"), "fiscal_year": elem.get("fiscal_year"),
            "unit": elem.get("unit"), "layer1_matched": elem.get("layer1_matched"),
            "prefecture_derived": elem.get("prefecture_derived"),
            "estat_prefecture_name": elem.get("estat_prefecture_name"),
            "estat_area_name": elem.get("estat_area_name"),
            "org_type_code": elem.get("org_type_code") or elem.get("organization_type_code"),
            "provenance_json": json.dumps(elem.get("provenance"),
                                          ensure_ascii=False, sort_keys=True),
            "n_tables": len(elem["tables"]), "n_rows": b_rows, "n_cells": b_cells,
        })
        index.append({
            "municipality_code": code, "prefecture": elem.get("prefecture"),
            "area": elem.get("area"),
            "org_type_code": elem.get("org_type_code") or elem.get("organization_type_code"),
            "record_sha256": rec_sha,
            "record_sha256_basis": "sha256 of canonical re-serialization (json.dumps, sort_keys, ensure_ascii=False, separators=(',',':')) of the body's record in the source JSON",
            "source_files": cellmap.body_source_files(elem, fmt),
            "n_tables": len(elem["tables"]), "n_rows": b_rows, "n_cells": b_cells,
            "parquet_files": [os.path.basename(bodies_path),
                              os.path.basename(columns_path),
                              os.path.basename(cells_path)],
        })
    flush()
    writer.close()

    pq.write_table(pa.table({k: pa.array([b[k] for b in bodies],
                                          type=bodies_schema.field(k).type)
                             for k in bodies_schema.names}),
                   bodies_path, compression="zstd")
    col_rows = {k: [] for k in columns_schema.names}
    for (tno, sid, _occ), d in sorted(coldefs.items(),
                                key=lambda kv: (kv[0][0], kv[1]["part_seq"], str(kv[0][1]))):
        for (ck, label, purpose, sub) in d["columns"]:
            col_rows["table_no"].append(tno)
            col_rows["table_name"].append(d["table_name"])
            col_rows["stat_inf_id"].append(sid)
            col_rows["source_file"].append(d["source_file"])
            col_rows["part_seq"].append(d["part_seq"])
            col_rows["column_key"].append(ck)
            col_rows["label"].append(label)
            col_rows["purpose"].append(purpose)
            col_rows["sub"].append(sub)
    pq.write_table(pa.table({k: pa.array(col_rows[k], type=columns_schema.field(k).type)
                             for k in columns_schema.names}),
                   columns_path, compression="zstd")

    idx_name = f"FY{year}{'-ext' if kind == 'ext' else ''}-index.json"
    with open(os.path.join(idxdir, idx_name), "w") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)

    stage1 = {
        "records": len(bodies), "duplicate_codes": dup_codes,
        "codes_sorted_ascending": codes_sorted,
        "rows_total": tot_rows, "cells_total": tot_cells,
        "parts_appearances_total": tot_parts if fmt == "parts" else None,
        "distinct_parts": len(coldefs),
        "value_type_census": type_census,
        "rows_with_keyset_mismatch": keyset_bad_rows if fmt == "parts" else None,
        "inconsistencies": inconsistencies,
        "inconsistency_counts": inc_counts,
    }
    result["stage1_internal"] = stage1
    result["source_size_bytes"] = os.path.getsize(src)
    result["source_sha256"] = src_sha
    result["parquet_sizes"] = {os.path.basename(p): os.path.getsize(p)
                               for p in (bodies_path, columns_path, cells_path)}
    result["convert_seconds"] = round(time.time() - t0, 1)

    meta = {
        "dataset": f"layer15 FY{year} {'extension (non-priority tables)' if kind == 'ext' else 'priority (main) tables'}",
        "source_file": f"layer15/{src_name}",
        "source_size_bytes": result["source_size_bytes"],
        "source_sha256": src_sha,
        "fiscal_year": year, "bodies": len(bodies),
        "rows_total": tot_rows, "cells_total": tot_cells,
        "parts_appearances_total": tot_parts if fmt == "parts" else None,
        "distinct_parts": len(coldefs),
        "inconsistencies": inconsistencies,
        "format_note": ("legacy main format (FY2020-2022): no parts in source; "
                        "stat_inf_id is null, column_key = value label, cross-table "
                        "rows keep (purpose, detail, is_purpose_total, column_label) "
                        "as canonical JSON in row_name"
                        ) if fmt == "legacy" else
                       "parts format; main FY2023-2025 cross tables are part lists with per-part table_no 07-13",
        "layout_note": "Per SORTING_RULES_draft.md: municipality is the unit; prefecture is a column attribute, not a folder.",
    }
    meta_name = f"FY{year}{'-ext' if kind == 'ext' else ''}-meta.json"
    with open(os.path.join(idxdir, meta_name), "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    # ---------- stage 2: full comparison Parquet vs JSON ----------
    t1 = time.time()
    pf = pq.ParquetFile(cells_path)
    parquet_rows = pf.metadata.num_rows
    batch_iter = pf.iter_batches(batch_size=BATCH, columns=cells_schema.names)
    cur_lists = None
    cur_pos = 0

    def next_batch_lists():
        nonlocal cur_lists, cur_pos
        try:
            b = next(batch_iter)
        except StopIteration:
            return None
        cur_lists = [b.column(i).to_pylist() for i in range(len(cells_schema.names))]
        cur_pos = 0
        return cur_lists

    compared = mismatches = 0
    first_mismatches = []
    exp_buf = []
    pq_buf = []
    body_cell_counts_pq = {}

    def drain(final=False):
        nonlocal compared, mismatches, cur_pos
        while exp_buf and (final or len(pq_buf) >= len(exp_buf)):
            n = min(len(exp_buf), len(pq_buf))
            if n == 0:
                break
            e_seg, p_seg = exp_buf[:n], pq_buf[:n]
            if e_seg != p_seg:
                for e, p in zip(e_seg, p_seg):
                    compared += 1
                    if e != p:
                        mismatches += 1
                        if len(first_mismatches) < 5:
                            first_mismatches.append([e, p])
            else:
                compared += n
            del exp_buf[:n]
            del pq_buf[:n]

    exp_codes = []
    for elem in stream_records(src, prefix):
        exp_codes.append(elem["municipality_code"])
        for cell in cellmap.iter_cells(elem, fmt):
            exp_buf.append(cell)
            if len(exp_buf) >= BATCH:
                # pull parquet side
                while len(pq_buf) < len(exp_buf):
                    if next_batch_lists() is None:
                        break
                    cols = cur_lists
                    pq_buf.extend(zip(*cols))
                drain()
    while True:
        if next_batch_lists() is None:
            break
        pq_buf.extend(zip(*cur_lists))
    drain(final=True)
    leftover_exp = len(exp_buf)
    leftover_pq = len(pq_buf)

    bodies_tbl = pq.read_table(bodies_path)
    pq_codes = bodies_tbl.column("municipality_code").to_pylist()
    bodies_match = (pq_codes == exp_codes)
    stage2 = {
        "parquet_cells_rows": parquet_rows,
        "cells_compared": compared, "cell_mismatches": mismatches,
        "first_mismatches": [[list(e), list(p)] for e, p in first_mismatches],
        "leftover_expected": leftover_exp, "leftover_parquet": leftover_pq,
        "bodies_codes_match_in_order": bodies_match,
        "bodies_rows": bodies_tbl.num_rows,
        "seconds": round(time.time() - t1, 1),
    }
    result["stage2_verify"] = stage2
    result["finished"] = datetime.datetime.now().isoformat()
    result["total_seconds"] = round(time.time() - t0, 1)

    res_name = f"FY{year}{'-ext' if kind == 'ext' else ''}-result.json"
    with open(os.path.join(idxdir, res_name), "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    # ---------- log ----------
    log_path = os.path.join(ROOT, "layer15_work", "format_trial",
                            "FULL_CONVERSION_LOG.md")
    ok = (mismatches == 0 and leftover_exp == 0 and leftover_pq == 0
          and bodies_match and parquet_rows == tot_cells)
    with open(log_path, "a") as f:
        f.write(f"\n## {tag} — {'OK' if ok else '要確認'}\n\n")
        f.write(f"- 元JSON: {result['source_size_bytes']:,} バイト / SHA256 `{src_sha[:16]}…`\n")
        f.write(f"- Parquet: bodies {result['parquet_sizes'][os.path.basename(bodies_path)]:,} + "
                f"columns {result['parquet_sizes'][os.path.basename(columns_path)]:,} + "
                f"cells {result['parquet_sizes'][os.path.basename(cells_path)]:,} バイト\n")
        f.write(f"- 1段（内部整合）: 団体 {len(bodies):,}（重複コード {dup_codes}）/ 行 {tot_rows:,} / "
                f"セル {tot_cells:,} / 値の型 {type_census} / コード昇順 {codes_sorted} / "
                f"キー集合不一致行 {keyset_bad_rows if fmt == 'parts' else '対象外（旧形式）'} / "
                f"不整合メモ {len(inconsistencies)} 件（種類別 {inc_counts}）\n")
        f.write(f"- 2段（変換後照合）: 全セル {compared:,} 件比較・不一致 {mismatches} / "
                f"残余 exp {leftover_exp}・pq {leftover_pq} / bodies コード順一致 {bodies_match}\n")
        f.write(f"- 所要: 変換 {result['convert_seconds']} 秒 + 照合 {stage2['seconds']} 秒\n")
    print(json.dumps({"tag": tag, "ok": ok, "cells": tot_cells,
                      "mismatches": mismatches}, ensure_ascii=False))


if __name__ == "__main__":
    main()
