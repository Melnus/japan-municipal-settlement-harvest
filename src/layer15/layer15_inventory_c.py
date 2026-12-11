#!/usr/bin/env python3
"""Layer 1.5 (agent C): build the integrated inventory for ALL datasets
(all 5 survey years x all tables) from
  - layer15_work/catalog_all.json   (e-Stat listing, C)
  - layer15_work/fetch_log_a.json   (agent A downloads)
  - layer15_work/fetch_log_b.json   (agent B downloads)
  - layer15_work/fetch_log_c.json   (agent C downloads)
  - sources_layer15/ form workbooks (table-number -> title map per year)
Outputs layer15_work/inventory_all.json and layer15_work/inventory_all.md.
No network access, no parsing of data files (storage inventory only).
"""
import json
import re
from pathlib import Path

import openpyxl

BASE_DIR = Path(__file__).resolve().parent.parent
WORK = BASE_DIR / "layer15_work"
SRC = BASE_DIR / "sources_layer15"
YEARS = [2021, 2022, 2023, 2024, 2025]

import sys
sys.path.insert(0, str(BASE_DIR / "src"))
from layer15_fetch_c import classify, clean_title  # noqa: E402


def form_titles(year):
    """sheet-number -> title from the stored 調査表様式 workbooks of a year."""
    out = {}
    for f in sorted(SRC.glob(f"survey{year}_form_*.xlsx")):
        try:
            wb = openpyxl.load_workbook(f, read_only=True)
        except Exception:
            continue
        for sn in wb.sheetnames:
            ws = wb[sn]
            title = None
            for row in ws.iter_rows(min_row=1, max_row=20, values_only=True):
                for v in row:
                    if v and isinstance(v, str):
                        s = v.strip()
                        if re.search(r"(状況|内訳|実績|使途|現在高|償還|加入|収支|歳入|経費|事業費|負担金|繰越|基金|財産区|選挙費|道路|施設|組合)", s) \
                                and "表番号" not in s and len(s) >= 3 and "地方財政状況調査表" not in s:
                            title = s
                            break
                if title:
                    break
            num = sn.split("_")[0]
            out.setdefault(num, title)
    return out


def load_log(name):
    p = WORK / name
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else data.get("entries", [])


def main():
    catalog = json.loads((WORK / "catalog_all.json").read_text(encoding="utf-8"))
    logs = {"A": load_log("fetch_log_a.json"),
            "B": load_log("fetch_log_b.json"),
            "C": load_log("fetch_log_c.json")}
    # statInfId -> download record per agent
    by_sid = {}
    for agent, entries in logs.items():
        for e in entries:
            sid = e.get("statInfId")
            if sid:
                by_sid.setdefault(sid, {})[agent] = e

    forms = {y: form_titles(y) for y in YEARS}

    # Per-year dataset records with resolved table numbers.
    # Table number sources: A/B log table_no, C log table_no (from server
    # filename), else form-title match, else None.
    datasets = []  # one per (year, dataset)
    for year in YEARS:
        recs = classify(catalog[str(year)])
        last_head = ""
        for rec in recs:
            t = rec["title"]
            if t.startswith("〃"):
                resolved = last_head + re.sub(r"^〃[\s　]*", "", t)
            else:
                resolved = t
                m = re.search(r"（その|\(1\)|（1）", t)
                if m:
                    last_head = t[:m.start()]
            rec["resolved_title"] = resolved
            sid_xl = rec["files"].get("0", {}).get("statInfId")
            sid_any = sid_xl or next(iter(rec["files"].values()))["statInfId"]
            table = None
            stored_by = []
            for agent in "ABC":
                e = by_sid.get(sid_any, {}).get(agent)
                if e and e.get("status") == "ok":
                    stored_by.append(agent)
                    t = e.get("table_no")
                    if t is not None and t != "":
                        table = int(t) if str(t).isdigit() else table
            datasets.append({
                "survey_year": year,
                "fiscal_year": year - 1,
                "title": rec["title"],
                "resolved_title": rec.get("resolved_title", rec["title"]),
                "note": rec["note"],
                "updated": rec["updated"],
                "statInfId_excel": sid_xl,
                "formats": sorted({v["label"] for v in rec["files"].values()}),
                "priority_ab": rec["priority_ab"],
                "table_no": table,
                "stored_by": stored_by,
            })

    # Canonical name per table number: most common resolved dataset title
    # (〃 resolved by classify order is not possible here; use form titles
    # first, then dataset titles without 〃).
    from collections import Counter
    name_votes = {}
    for d in datasets:
        if d["table_no"] is not None:
            base = re.sub(r"_\d+$", "", d.get("resolved_title", d["title"]))
            name_votes.setdefault(d["table_no"], Counter())[base] += 1
    # Dataset titles are the most specific (they carry subtitles such as
    # （復旧・復興事業分）); form-sheet titles are only a fallback because a
    # few form sheets yield a row label instead of the table title.
    table_names = {}
    for num, counter in name_votes.items():
        table_names[num] = counter.most_common(1)[0][0]
    for y in YEARS:
        for num, title in forms[y].items():
            if title and num.isdigit() and int(num) not in table_names:
                table_names[int(num)] = title

    # Build per-table inventory rows.
    tables = {}
    for d in datasets:
        key = d["table_no"]
        if key is None:
            key = "unassigned:" + d["title"]
        row = tables.setdefault(key, {
            "table_no": d["table_no"],
            "table_name": table_names.get(d["table_no"], d["title"]),
            "priority_ab": d["priority_ab"],
            "years": {},
        })
        row["years"][str(d["survey_year"])] = {
            "exists": True,
            "datasets": row["years"].get(str(d["survey_year"]), {}).get("datasets", []) + [{
                "title": d["title"],
                "resolved_title": d.get("resolved_title", d["title"]),
                "statInfId": d["statInfId_excel"],
                "formats": d["formats"],
                "updated": d["updated"],
                "note": d["note"],
                "stored_by": d["stored_by"],
            }],
        }

    inventory = {
        "source": "e-Stat 地方財政状況調査 個別データ 市町村分 (00200251)",
        "survey_years": YEARS,
        "generated_by": "agent C (layer15_inventory_c.py)",
        "tables": [tables[k] for k in sorted(tables, key=lambda x: (isinstance(x, str), x))],
        "form_only_numbers": {},
    }
    # Numbers that have a form sheet but no dataset in a given year.
    all_dataset_tables = {d["table_no"] for d in datasets if d["table_no"] is not None}
    for y in YEARS:
        form_nums = {int(n) for n in forms[y] if n.isdigit()}
        inventory["form_only_numbers"][str(y)] = sorted(form_nums - all_dataset_tables)

    (WORK / "inventory_all.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=1), encoding="utf-8")

    # Markdown
    lines = []
    lines.append("# 第1.5層 統合棚卸し（e-Stat 地方財政状況調査 個別データ・市町村分）")
    lines.append("")
    lines.append("調査年月2021〜2025年（FY2020〜FY2024分）、全データセット×全年度。")
    lines.append("「保管」: A/B = 優先表として担当A/Bが保管・解析、C = 担当Cが保管（解析なし）。")
    lines.append("")
    hdr = "| 表番号 | 表名 | " + " | ".join(f"調査{y}年" for y in YEARS) + " | 担当・解析 |"
    lines.append(hdr)
    lines.append("|" + "---|" * (3 + len(YEARS)))
    for row in inventory["tables"]:
        cells = []
        for y in YEARS:
            yd = row["years"].get(str(y))
            if not yd:
                cells.append("―（なし）")
            else:
                ds = yd["datasets"]
                fmts = "/".join(sorted({f for d in ds for f in d["formats"]}))
                upd = ds[0]["updated"]
                stored = sorted({a for d in ds for a in d["stored_by"]})
                mark = "保管済(" + ",".join(stored) + ")" if stored else "未保管"
                cells.append(f"{len(ds)}件 {fmts} {upd} {mark}")
        who = "A/B担当で解析" if row["priority_ab"] else "C保管のみ（解析なし）"
        tno = f"{row['table_no']:02d}" if isinstance(row["table_no"], int) else "―"
        lines.append(f"| {tno} | {row['table_name']} | " + " | ".join(cells) + f" | {who} |")
    lines.append("")
    lines.append("## 様式のみでデータセットが無い表番号（年度別）")
    for y in YEARS:
        nums = inventory["form_only_numbers"][str(y)]
        lines.append(f"- 調査{y}年: " + ("、".join(f"{n:02d}" for n in nums) if nums else "なし"))
    lines.append("")
    lines.append("## 表構成の変化・特記事項")
    lines.append("- データセット総数・表番号構成は全5年度とも同一（各年131データセット、様式シート75表）。この期間に新設・廃止された表はない。")
    lines.append("- 欠番（様式・データセットとも存在しない）: 17,18,24,25,26,31,35,38,39,49,54,55,58,59,61,62,65,66,67,68,69,88,91,92。")
    lines.append("- 表題の表記変更（同一表・同一内容）: 調査2023年から「県営事業負担金等、投資的経費の状況」→「県営事業負担金等」（23表）、「歳入の状況　歳入内訳（復旧・復興／全国防災事業分）」→「歳入内訳（同）」（41/42表）。調査2024年のみ「一時借入金の状況」「一部事務組合負担金等の性質別内訳の状況」に _1 の枝番が付いた（_2 は無し）。調査2024年から「公営企業（法適）等に対する繰出し等の状況」に _1 が付いた（28表、2025年も継続）。")
    lines.append("- ファイル差し替え（調査2024年分）: 47表 扶助費の内訳_1/_2（2025-06-25差し替え、公開（更新）日も同日）、11表 歳出内訳及び財源内訳（その５）_2 と 32表 資金収支の状況_2（2025-05-08差し替え）。保管ファイルは差し替え後の現行版。")
    lines.append("- 作成要領のみ PDF 形式（Excel なし）。それ以外の全データセットに Excel がある。")
    lines.append("- 重複保管: 調査2021年 12表_1 は担当C・担当Bの双方が保管（C側は担当分担の確定前に取得）。")
    lines.append("- 目的別単独表は 20表「維持補修費及び受託事業費の目的別の状況」で、A/B の優先範囲（02,04,05,07〜14,20表）に含まれることを A/B の取得ログで確認した。")
    (WORK / "inventory_all.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("tables:", len(inventory["tables"]), "datasets:", len(datasets))


if __name__ == "__main__":
    main()
