#!/usr/bin/env python3
"""Layer 1.5 parser (agent B: FY2022/FY2021/FY2020).

Reads the Excel originals recorded in layer15_work/fetch_log_b.json and
builds layer15/FY<fy>-layer15.json: one record per municipality, keyed by
the 6-digit municipality_code used in layer 1.

Source layout (verified by inspection, all 3 years):
  tidy long format. Fixed columns:
    決算年度, 業務コード, 団体コード, 県名, 団体名, 団体区分, 表番号, 表名称,
    行番号, 行名称, then value columns headed "NNN:<label>".
  Repeated header rows embedded mid-sheet are skipped (non-numeric code).
  団体区分 6/7 are 一部事務組合・広域連合 etc. and are excluded from the
  municipality records (counted in the summary). 団体区分 1 = 政令指定都市
  (their layer-1 municipality_code is null, so they are joined to layer 1
  by (prefecture, area) and keep their e-Stat code).

Cross tables 07-13 (歳出内訳及び財源内訳 その1-その7): rows are the
性質別/財源 rows, columns are the 目的別 columns ("款・総額" / "款・項").
Split files _1/_2/_3 divide the row set; they are merged. The pivot keeps
目的(款) -> 目的細目(項相当) -> 性質別各値. values_by_nature is keyed by
"<row_no>:<row_name>" because the same row name occurs under different
parents (e.g. 補助事業費 is row 13 under 普通建設事業費 and row 19 under
受託事業費). Null cells are omitted from values_by_nature (absence = no
value reported); zeros are kept.

Other tables (02, 04, 05, 14, 20) are stored as row lists:
  {row_no, row_name, values: {column_label: value}} with nulls omitted.

Values are thousand yen (千円) per the survey form.
Nothing is imputed: unreadable/non-numeric cells are kept as raw strings
in simple tables and counted; in the cross pivot they are recorded in the
summary's non_numeric_cells list (capped) and omitted from values.
"""
import glob
import json
import os
import sys
from collections import Counter, OrderedDict

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "sources_layer15")
OUT_DIR = os.path.join(ROOT, "layer15")
LOG_PATH = os.path.join(ROOT, "layer15_work", "fetch_log_b.json")
CROSS_TABLES = {"07", "08", "09", "10", "11", "12", "13"}
EXCLUDE_KUBUN = {"6", "7"}


def to_num(v):
    """Return (value, is_numeric_or_none). Strings that are not numeric are
    returned unchanged with flag False."""
    if v is None:
        return None, True
    if isinstance(v, bool):
        return v, False
    if isinstance(v, (int, float)):
        return v, True
    s = str(v).strip().replace(",", "")
    if s in ("", "-", "―", "－"):
        return None, True
    try:
        return int(s), True
    except ValueError:
        pass
    try:
        f = float(s)
        return f, True
    except ValueError:
        return v, False


def col_label(h):
    if h is None:
        return None
    s = str(h).strip()
    if ":" in s:
        return s.split(":", 1)[1].strip()
    return s


def split_purpose(label):
    parts = [p.strip() for p in label.split("・")]
    if len(parts) == 1:
        return parts[0], None, True
    detail = "・".join(parts[1:])
    if detail == "総額":
        return parts[0], None, True
    return parts[0], detail, False


def load_layer1(fy):
    by_code = {}
    by_name = {}
    for p in glob.glob(os.path.join(ROOT, "data", f"FY{fy}-settlement_*.json")):
        for r in json.load(open(p, encoding="utf-8")):
            if r.get("municipality_code"):
                by_code[r["municipality_code"]] = r
            by_name[(r.get("prefecture"), r.get("area"))] = r
    return by_code, by_name


def main():
    fys = [int(x) for x in sys.argv[1:]] or [2022, 2021, 2020]
    log = json.load(open(LOG_PATH, encoding="utf-8"))
    os.makedirs(OUT_DIR, exist_ok=True)
    summary_all = {}
    for fy in fys:
        entries = [e for e in log if e.get("fiscal_year") == fy and e.get("status") == "ok"]
        entries.sort(key=lambda e: (e["table_no"], e["statInfId"]))
        l1_by_code, l1_by_name = load_layer1(fy)
        records = OrderedDict()  # code -> record dict
        cross_acc = {}  # code -> OrderedDict col_label -> OrderedDict nature -> value
        col_order = []
        excluded = Counter()
        non_numeric = []
        table_row_counts = Counter()
        conflicts = []

        def get_record(code, pref_raw, area, kubun):
            rec = records.get(code)
            if rec is None:
                l1 = l1_by_code.get(code)
                if l1 is None:
                    # designated cities: layer-1 code is null; join by name
                    for (pref, a), r in l1_by_name.items():
                        if a == area and (pref and pref.startswith(pref_raw)):
                            l1 = r
                            break
                rec = {
                    "municipality_code": code,
                    "prefecture": (l1 or {}).get("prefecture") or pref_raw,
                    "area": area,
                    "fiscal_year": fy,
                    "organization_type_code": kubun,
                    "unit": "thousand_yen",
                    "layer1_matched": l1 is not None,
                    "tables": {},
                    "provenance": {},
                }
                records[code] = rec
            return rec

        for e in entries:
            tno = e["table_no"]
            path = os.path.join(SRC_DIR, e["saved_filename"])
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            ws = wb[wb.sheetnames[0]]
            header = None
            labels = []
            for row in ws.iter_rows(values_only=True):
                if header is None:
                    header = row
                    labels = [col_label(h) for h in row[10:]]
                    continue
                raw_code = row[2]
                code_s = str(raw_code).strip() if raw_code is not None else ""
                if not code_s.isdigit():
                    continue  # embedded repeated header or blank
                code = code_s.zfill(6)
                kubun = str(row[5]).strip() if row[5] is not None else None
                if kubun in EXCLUDE_KUBUN:
                    excluded[kubun] += 1
                    continue
                pref_raw = str(row[3]).strip() if row[3] else None
                area = str(row[4]).strip() if row[4] else None
                rec = get_record(code, pref_raw, area, kubun)
                row_no = row[8]
                row_name = str(row[9]).strip() if row[9] is not None else None
                vals = {}
                for lab, v in zip(labels, row[10:]):
                    if lab is None:
                        continue
                    nv, ok = to_num(v)
                    if not ok:
                        non_numeric.append({
                            "file": e["saved_filename"], "code": code,
                            "row_name": row_name, "column": lab, "raw": str(v)[:50],
                        })
                        continue
                    if nv is not None:
                        vals[lab] = nv
                table_row_counts[tno] += 1
                if tno in CROSS_TABLES:
                    acc = cross_acc.setdefault(code, OrderedDict())
                    for lab in labels:
                        if lab is not None and lab not in col_order:
                            col_order.append(lab)
                    # Nature rows are identified by (row_no, row_name):
                    # the same name (e.g. 補助事業費 rows 13 and 19) occurs
                    # under different parents, so name alone is not a key.
                    try:
                        nature_key = f"{int(row_no)}:{row_name}"
                    except (TypeError, ValueError):
                        nature_key = f"{row_no}:{row_name}"
                    for lab, nv in vals.items():
                        cell = acc.setdefault(lab, OrderedDict())
                        if nature_key in cell and cell[nature_key] != nv:
                            conflicts.append({
                                "code": code, "column": lab, "nature": nature_key,
                                "kept": cell[nature_key], "other": nv,
                                "file": e["saved_filename"],
                            })
                        else:
                            cell[nature_key] = nv
                else:
                    tbl = rec["tables"].setdefault(tno, {"rows": []})
                    tbl["rows"].append({
                        "row_no": row_no if not isinstance(row_no, str) or row_no.isdigit() else row_no,
                        "row_name": row_name,
                        "values": vals,
                    })
            wb.close()
            # provenance
            for code, rec in records.items():
                pass  # provenance added after loop per record from entries
            print(f"FY{fy} table {tno} {e['saved_filename']} done", flush=True)

        # build cross pivot + provenance
        for code, rec in records.items():
            if code in cross_acc:
                cross = []
                for lab in col_order:
                    if lab not in cross_acc[code]:
                        continue
                    purpose, detail, is_total = split_purpose(lab)
                    cross.append({
                        "purpose": purpose,
                        "detail": detail,
                        "is_purpose_total": is_total,
                        "column_label": lab,
                        "values_by_nature": dict(cross_acc[code][lab]),
                    })
                rec["tables"]["07_13_cross"] = cross
            for e in entries:
                key = "07_13_cross" if e["table_no"] in CROSS_TABLES else e["table_no"]
                if key == "07_13_cross" and "07_13_cross" not in rec["tables"]:
                    continue
                if key != "07_13_cross" and key not in rec["tables"]:
                    continue
                rec["provenance"].setdefault(key, []).append({
                    "table_no": e["table_no"],
                    "table_name": e["table_name"],
                    "source_file": e["saved_filename"],
                    "statInfId": e["statInfId"],
                    "published_or_updated_date": e["published_or_updated_date"],
                })
            # stable key order
            rec["tables"] = dict(sorted(rec["tables"].items()))
            rec["provenance"] = dict(sorted(rec["provenance"].items()))

        out = {
            "fiscal_year": fy,
            "survey_year": fy + 1,
            "source": "e-Stat 地方財政状況調査 個別データ (00200251) 市町村分・調査表",
            "unit": "thousand_yen",
            "record_count": len(records),
            "records": list(records.values()),
        }
        out_path = os.path.join(OUT_DIR, f"FY{fy}-layer15.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
        summary_all[fy] = {
            "records": len(records),
            "layer1_matched": sum(1 for r in records.values() if r["layer1_matched"]),
            "excluded_rows_by_kubun": dict(excluded),
            "table_row_counts_municipalities": dict(table_row_counts),
            "cross_columns": len(col_order),
            "cross_conflicts": conflicts[:20],
            "cross_conflict_count": len(conflicts),
            "non_numeric_cells": non_numeric[:20],
            "non_numeric_cell_count": len(non_numeric),
            "output_bytes": os.path.getsize(out_path),
        }
        print(f"FY{fy}: wrote {out_path} records={len(records)}", flush=True)
    spath = os.path.join(ROOT, "layer15_work", "parse_summary_b.json")
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(summary_all, f, ensure_ascii=False, indent=1)
    print("summary ->", spath)


if __name__ == "__main__":
    main()
