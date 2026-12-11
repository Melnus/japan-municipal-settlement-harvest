#!/usr/bin/env python3
# Routine (established 2026-12-10): Layer 1.5 JSON -> Parquet conversion.
# Canonical copy kept in src/; the format_trial originals were the test versions.
"""Stage 3 (join checks) for one fiscal year:
- ext codes <-> main codes (same year, full sets)
- Layer 1.5 municipalities (org_type not in 6/7) <-> Layer 1 codes
  (same year; FY2025 has no Layer 1, so FY2024 Layer 1 is used, as in the
  format trial, and labelled as such).
Writes FY<year>-stage3.json into the year's index/ and appends a log section.
"""
import ijson, json, glob, os, sys
import pyarrow.parquet as pq

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MUNI_EXCLUDE = ("6", "7")


def codes_and_org(path):
    t = pq.read_table(path, columns=["municipality_code", "org_type_code"])
    return t.column("municipality_code").to_pylist(), t.column("org_type_code").to_pylist()


def layer1_codes(year):
    codes, nulls = [], 0
    files = sorted(glob.glob(os.path.join(ROOT, "data", f"FY{year}-settlement_*.json")))
    for path in files:
        with open(path, "rb") as f:
            for elem in ijson.items(f, "item"):
                c = elem.get("municipality_code")
                if c is None:
                    nulls += 1
                else:
                    codes.append(c)
    return files, codes, nulls


def set_report(a, b):
    sa, sb = set(a), set(b)
    return {"a_total": len(a), "b_total": len(b),
            "a_unique": len(sa), "b_unique": len(sb),
            "a_duplicates": len(a) - len(sa), "b_duplicates": len(b) - len(sb),
            "matched": len(sa & sb),
            "only_in_a": len(sa - sb), "only_in_b": len(sb - sa),
            "only_in_a_sample": sorted(sa - sb)[:10],
            "only_in_b_sample": sorted(sb - sa)[:10]}


def main():
    year = int(sys.argv[1])
    ydir = os.path.join(ROOT, "layer15_parquet", f"FY{year}")
    idxdir = os.path.join(ydir, "index")
    main_codes, main_org = codes_and_org(os.path.join(ydir, f"FY{year}-layer15-bodies.parquet"))
    ext_codes, ext_org = codes_and_org(os.path.join(ydir, f"FY{year}-layer15-ext-bodies.parquet"))

    out = {"year": year}
    out["ext_vs_main"] = set_report(ext_codes, main_codes)
    surplus = sorted(set(ext_codes) - set(main_codes))
    org_of = dict(zip(ext_codes, ext_org))
    out["ext_vs_main"]["only_in_ext_by_org_type"] = {}
    for c in surplus:
        o = org_of.get(c)
        out["ext_vs_main"]["only_in_ext_by_org_type"][o] = \
            out["ext_vs_main"]["only_in_ext_by_org_type"].get(o, 0) + 1

    ext_muni = [c for c, o in zip(ext_codes, ext_org) if o not in MUNI_EXCLUDE]
    main_muni = [c for c, o in zip(main_codes, main_org) if o not in MUNI_EXCLUDE]
    l1_year = year if year <= 2024 else 2024
    files, l1, l1_nulls = layer1_codes(l1_year)
    out["layer1"] = {"year_used": l1_year,
                     "note": "same-year Layer 1" if l1_year == year else
                             "FY2025 Layer 1 unpublished; FY2024 Layer 1 used (as in format trial)",
                     "files": len(files), "records": len(l1) + l1_nulls,
                     "null_codes": l1_nulls,
                     "non_str_or_len_ne_6": sum(1 for c in l1
                                                if not isinstance(c, str) or len(c) != 6)}
    out["ext_muni_vs_layer1"] = set_report(ext_muni, l1)
    out["main_muni_vs_layer1"] = set_report(main_muni, l1)
    out["code_type_check"] = {
        "l15_all_str_len6": all(isinstance(c, str) and len(c) == 6
                                for c in main_codes + ext_codes)}

    with open(os.path.join(idxdir, f"FY{year}-stage3.json"), "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    log_path = os.path.join(ROOT, "layer15_work", "format_trial",
                            "FULL_CONVERSION_LOG.md")
    em, mm = out["ext_vs_main"], out["ext_muni_vs_layer1"]
    with open(log_path, "a") as f:
        f.write(f"\n## FY{year} 3段（結合）\n\n")
        f.write(f"- 拡張↔本体: 拡張 {em['a_total']:,} / 本体 {em['b_total']:,}、"
                f"一致 {em['matched']:,}、拡張のみ {em['only_in_a']}（org_type別 "
                f"{out['ext_vs_main']['only_in_ext_by_org_type']}）、本体のみ {em['only_in_b']}、"
                f"重複 拡 {em['a_duplicates']}・本 {em['b_duplicates']}\n")
        f.write(f"- 第1.5層市町村（拡張・org 6/7除く {len(ext_muni):,}）↔ 第1層 FY{l1_year}: "
                f"一致 {mm['matched']:,}、1.5のみ {mm['only_in_a']}、第1層のみ {mm['only_in_b']}、"
                f"第1層コード null {l1_nulls}・型異常 {out['layer1']['non_str_or_len_ne_6']}\n")
        f.write(f"- 本体市町村↔第1層も FY{year}-stage3.json に記録。コード型（6桁文字列）: "
                f"{out['code_type_check']['l15_all_str_len6']}\n")
    print(json.dumps({"year": year, "ext_vs_main_only_ext": em["only_in_a"],
                      "ext_vs_main_only_main": em["only_in_b"],
                      "muni_vs_l1": [mm["only_in_a"], mm["only_in_b"]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
