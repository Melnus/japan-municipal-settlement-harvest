#!/usr/bin/env python3
# Routine (established 2026-12-10): stage-3 join checks for the Layer 1
# and Layer 2 Parquet conversions.
"""Stage 3 (joins) for the Layer 1 / Layer 2 Parquet sets:
- Layer 1 codes (from layer1_parquet bodies) <-> Layer 1.5 main
  municipalities (org_type_code not in 6/7, from layer15_parquet
  bodies), same fiscal year, FY2020-FY2024.
- Layer 2 codes (14 bodies, FY2024) <-> Layer 1 FY2024 codes.
Writes FY<year>-layer1-stage3.json into layer1_parquet/FY<year>/index/
and FY2024-layer2-stage3.json into layer2_parquet/FY2024/index/.
"""
import json
import os
import sys

import pyarrow.parquet as pq

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MUNI_EXCLUDE = ("6", "7")


def set_report(a, b):
    sa, sb = set(a), set(b)
    return {"a_total": len(a), "b_total": len(b),
            "a_unique": len(sa), "b_unique": len(sb),
            "a_duplicates": len(a) - len(sa),
            "b_duplicates": len(b) - len(sb),
            "matched": len(sa & sb),
            "only_in_a": len(sa - sb), "only_in_b": len(sb - sa),
            "only_in_a_sample": sorted(sa - sb)[:10],
            "only_in_b_sample": sorted(sb - sa)[:10]}


def codes(path, columns):
    t = pq.read_table(path, columns=columns)
    return t.to_pylist()


def main():
    summary = {}
    for year in (2020, 2021, 2022, 2023, 2024):
        l1 = [r["municipality_code"] for r in codes(
            os.path.join(ROOT, "layer1_parquet", f"FY{year}",
                         f"FY{year}-layer1-bodies.parquet"),
            ["municipality_code"])]
        l15 = codes(os.path.join(ROOT, "layer15_parquet", f"FY{year}",
                                 f"FY{year}-layer15-bodies.parquet"),
                    ["municipality_code", "org_type_code"])
        l15_muni = [r["municipality_code"] for r in l15
                    if r["org_type_code"] not in MUNI_EXCLUDE]
        rep = {"year": year,
               "layer1_vs_layer15_main_municipalities":
                   set_report(l1, l15_muni),
               "layer15_main_bodies_total": len(l15)}
        idx = os.path.join(ROOT, "layer1_parquet", f"FY{year}", "index")
        with open(os.path.join(idx, f"FY{year}-layer1-stage3.json"), "w",
                  encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
        r = rep["layer1_vs_layer15_main_municipalities"]
        summary[f"FY{year}"] = {"matched": r["matched"],
                                "only_l1": r["only_in_a"],
                                "only_l15": r["only_in_b"]}

    l2 = [r["municipality_code"] for r in codes(
        os.path.join(ROOT, "layer2_parquet", "FY2024",
                     "FY2024-layer2-bodies.parquet"),
        ["municipality_code"])]
    l1_2024 = [r["municipality_code"] for r in codes(
        os.path.join(ROOT, "layer1_parquet", "FY2024",
                     "FY2024-layer1-bodies.parquet"),
        ["municipality_code"])]
    rep2 = {"year": 2024, "layer2_vs_layer1": set_report(l2, l1_2024)}
    idx2 = os.path.join(ROOT, "layer2_parquet", "FY2024", "index")
    with open(os.path.join(idx2, "FY2024-layer2-stage3.json"), "w",
              encoding="utf-8") as f:
        json.dump(rep2, f, ensure_ascii=False, indent=1)
    r2 = rep2["layer2_vs_layer1"]
    summary["layer2_vs_layer1_FY2024"] = {
        "layer2_bodies": r2["a_total"], "matched": r2["matched"],
        "only_in_layer2": r2["only_in_a"]}
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
