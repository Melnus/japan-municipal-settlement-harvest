#!/usr/bin/env python3
"""Layer 1.5 parser: builds layer15/FY{year}-layer15.json from the Excel files
in sources_layer15/ listed in layer15_work/fetch_log_a.json.

The e-Stat files are tidy: columns
  決算年度, 業務コード, 団体コード, 県名, 団体名, 団体区分, 表番号, 表名称, 行番号, 行名称,
  then value columns headed "NNN:名称".
For the cross tables (07-13) the value columns carry the purpose axis
("款・総額" / "款・項" / single 款) and the rows carry the nature axis
(性質別). Both axes are preserved verbatim; purpose columns are additionally
split into purpose (款) / sub (項相当, null for 総額 and single-name columns).

Values are kept as-is (unit: thousand yen, per MIC_AND_OTHER_DATABASES.md);
numeric strings become ints, empty cells become null. Nothing is imputed.

prefecture/area are taken from Layer 1 (layer1/FY{year}-settlement_*.json) when
the municipality_code matches, so Layer 1.5 joins cleanly on
municipality_code; otherwise the e-Stat 県名/団体名 are used and flagged.
"""
import glob
import json
import os
import sys
from collections import defaultdict

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CROSS_TABLES = {"07", "08", "09", "10", "11", "12", "13"}


def to_num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip().replace(",", "")
    if s in ("", "-", "―"):
        return None
    try:
        return int(s)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return s


def split_col(header):
    """'002:総務費・総額' -> {key, label, purpose, sub}"""
    if ":" in header:
        key, label = header.split(":", 1)
    else:
        key, label = header, header
    label = label.strip()
    parts = label.split("・")
    if len(parts) >= 2:
        purpose = parts[0]
        rest = "・".join(parts[1:])
        sub = None if rest == "総額" else rest
    else:
        purpose, sub = label, None
    return {"key": key.strip(), "label": label, "purpose": purpose, "sub": sub}


def parse_file(path):
    """Returns {code: {estat_pref, estat_name, rows:[...] }}, columns meta."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    it = ws.iter_rows(values_only=True)
    header = next(it)
    col_meta = []
    for h in header[10:]:
        if h is None:
            continue
        col_meta.append(split_col(str(h)))
    per_code = defaultdict(list)
    meta = {}
    skipped = []
    for row in it:
        if row is None or row[2] is None:
            continue
        code = str(row[2]).strip()
        if not code:
            continue
        # Codes arrive as text ('011002') in some files and as numbers
        # (11002 -> '11002', leading zero dropped) in others; normalize.
        if code.isdigit() and len(code) <= 6:
            code = code.zfill(6)
        else:
            # repeated header rows ('団体コード') and the national-total row
            # ('合計(全国)') are not municipalities: skip, but record them.
            skipped.append(code)
            continue
        meta[code] = {"estat_pref": row[3], "estat_name": row[4],
                      "org_type_code": str(row[5]).strip() if row[5] is not None else None}
        values = {}
        for j, cm in enumerate(col_meta):
            values[cm["key"]] = to_num(row[10 + j]) if 10 + j < len(row) else None
        per_code[code].append({
            "row_no": str(row[8]).strip() if row[8] is not None else None,
            "row_name": str(row[9]).strip() if row[9] is not None else None,
            "values": values,
        })
    wb.close()
    return per_code, col_meta, meta, skipped


def layer1_index(fy):
    idx = {}
    for path in glob.glob(os.path.join(ROOT, "data", f"FY{fy}-settlement_*.json")):
        for rec in json.load(open(path, encoding="utf-8")):
            code = rec.get("municipality_code")
            if code:
                idx[code] = {"prefecture": rec.get("prefecture"), "area": rec.get("area")}
    return idx


def build(fy):
    log = json.load(open(os.path.join(ROOT, "layer15_work", "fetch_log_a.json"), encoding="utf-8"))
    entries = [e for e in log if e.get("fiscal_year") == fy and e.get("status") == "ok"]
    entries.sort(key=lambda e: (e["table_no"], e["statInfId"]))
    l1 = layer1_index(fy)
    records = {}
    table_stats = {}

    def get_rec(code, meta):
        if code not in records:
            base = l1.get(code)
            records[code] = {
                "municipality_code": code,
                "prefecture": base["prefecture"] if base else meta["estat_pref"],
                "area": base["area"] if base else meta["estat_name"],
                "fiscal_year": fy,
                "unit": "thousand_yen",
                "layer1_matched": base is not None,
                "estat_prefecture_name": meta["estat_pref"],
                "estat_area_name": meta["estat_name"],
                "org_type_code": meta["org_type_code"],
                "tables": {},
                "provenance": [],
            }
        return records[code]

    for e in entries:
        tno = e["table_no"]
        path = os.path.join(ROOT, "sources_layer15", e["saved_filename"])
        print(f"parse FY{fy} table {tno} {e['saved_filename']}")
        per_code, col_meta, meta, skipped = parse_file(path)
        prov = {"table_no": tno, "table_name": e["table_name"],
                "statInfId": e["statInfId"], "source_file": e["saved_filename"],
                "server_filename": e.get("server_filename"),
                "published_or_updated_date": e["published_or_updated_date"]}
        part = {"table_no": tno, "table_name": e["table_name"],
                "statInfId": e["statInfId"], "source_file": e["saved_filename"],
                "columns": col_meta}
        n_rows = 0
        for code, rows in per_code.items():
            rec = get_rec(code, meta[code])
            part_for_rec = dict(part)
            part_for_rec["rows"] = rows
            n_rows += len(rows)
            if tno in CROSS_TABLES:
                rec["tables"].setdefault("07_13_cross", []).append(part_for_rec)
            else:
                key = {"02": "02", "04": "04", "05": "05", "14": "14", "20": "20"}[tno]
                slot = rec["tables"].setdefault(key, {"table_no": tno, "parts": []})
                slot["parts"].append(part_for_rec)
            if prov not in rec["provenance"]:
                rec["provenance"].append(prov)
        table_stats[f"{tno}:{e['statInfId']}"] = {
            "table_name": e["table_name"], "municipalities": len(per_code), "rows": n_rows,
            "skipped_non_code_rows": sorted(set(skipped))}
    out = [records[c] for c in sorted(records)]
    out_path = os.path.join(ROOT, "layer15", f"FY{fy}-layer15.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"wrote {out_path}: {len(out)} records")
    return table_stats, len(out)


if __name__ == "__main__":
    stats = {}
    for fy in [int(x) for x in sys.argv[1:]] or [2024, 2023]:
        s, n = build(fy)
        stats[fy] = {"records": n, "tables": s}
    print(json.dumps(stats, ensure_ascii=False, indent=1))
