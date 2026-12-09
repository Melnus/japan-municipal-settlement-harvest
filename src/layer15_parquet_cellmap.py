# Routine (established 2026-12-10): Layer 1.5 JSON -> Parquet conversion.
# Canonical copy kept in src/; the format_trial originals were the test versions.
"""Shared cell-mapping logic for Layer 1.5 JSON -> bodies/columns/cells Parquet.

Used by both full_convert.py (write) and its stage-2 verifier so the mapping
cannot diverge. Three source shapes are handled losslessly:

- "parts" format (all ext years; main FY2023-2025 simple tables):
  tables[tno] = {parts: [{table_no, statInfId, source_file, columns[], rows[]}]}
- "parts-list" format (main FY2023-2025 "07_13_cross"):
  tables["07_13_cross"] = [ {table_no, statInfId, source_file, columns[], rows[]} ]
  i.e. the list entries themselves are parts with their own table_no (07..13).
- "legacy" format (main FY2020-2022):
  simple tables: tables[g] = {rows: [{row_no:int, row_name, values:{label:val}}]}
  cross table:   tables["07_13_cross"] = [ {purpose, detail, is_purpose_total,
                                            column_label, values_by_nature:{nature:val}} ]
  Legacy mapping: stat_inf_id = None; column_key = the value-dict key;
  cross rows keep (purpose, detail, is_purpose_total, column_label) as a
  canonical JSON string in row_name, row_no = list index. Nothing is dropped
  and no per-table split is invented (the source itself merged tables 07-13).
"""
import json


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def record_stream_kind(elem, top_is_records_obj):
    return "legacy" if top_is_records_obj else "parts"


def iter_parts(elem):
    """Yield (table_no, stat_inf_id, source_file, table_name, columns, rows)
    for parts-shaped content. columns = list of dicts with key/label/purpose/sub.
    """
    for gkey, tbl in elem["tables"].items():
        if isinstance(tbl, dict) and "parts" in tbl:
            for part in tbl["parts"]:
                yield (part.get("table_no", gkey), part["statInfId"],
                       part["source_file"], part.get("table_name"),
                       part["columns"], part["rows"])
        elif isinstance(tbl, list):
            for entry in tbl:
                if isinstance(entry, dict) and "rows" in entry and "columns" in entry:
                    yield (entry.get("table_no", gkey), entry["statInfId"],
                           entry["source_file"], entry.get("table_name"),
                           entry["columns"], entry["rows"])


def iter_legacy(elem):
    """Yield (group_key, rows) where rows = list of (row_no_str, row_name,
    [(column_key, value), ...]) for legacy-shaped content."""
    for gkey, tbl in elem["tables"].items():
        if isinstance(tbl, dict) and "rows" in tbl:
            rows = [(str(r["row_no"]), r["row_name"], list(r["values"].items()))
                    for r in tbl["rows"]]
            yield gkey, rows
        elif isinstance(tbl, list):
            rows = []
            for i, entry in enumerate(tbl):
                rname = canon({
                    "purpose": entry["purpose"], "detail": entry["detail"],
                    "is_purpose_total": entry["is_purpose_total"],
                    "column_label": entry["column_label"],
                })
                rows.append((str(i), rname,
                             list(entry["values_by_nature"].items())))
            yield gkey, rows


def iter_cells(elem, kind):
    """Yield (code, table_no, stat_inf_id, row_no, row_name, column_key, value)
    in source order."""
    code = elem["municipality_code"]
    if kind == "parts":
        for tno, sid, _sf, _tn, _cols, rows in iter_parts(elem):
            for r in rows:
                for ck, v in r["values"].items():
                    yield (code, tno, sid, str(r["row_no"]), r["row_name"], ck, v)
    else:
        for gkey, rows in iter_legacy(elem):
            for row_no, row_name, items in rows:
                for ck, v in items:
                    yield (code, gkey, None, row_no, row_name, ck, v)


def count_rows(elem, kind):
    if kind == "parts":
        return sum(len(rows) for *_x, rows in iter_parts(elem))
    return sum(len(rows) for _g, rows in iter_legacy(elem))


def body_source_files(elem, kind):
    if kind == "parts":
        return sorted({sf for _t, _s, sf, _tn, _c, _r in iter_parts(elem)})
    files = set()
    prov = elem.get("provenance") or {}
    for entries in prov.values():
        for e in entries:
            if isinstance(e, dict) and e.get("source_file"):
                files.add(e["source_file"])
    return sorted(files)
