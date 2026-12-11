# -*- coding: utf-8 -*-
"""
修正4 (既存分): 確定14団体の parse_problems に内訳サマリを併記する。

parse_problems の元記録は消さない。各団体のデータJSONに
parse_problems_summary を追加し、総件数のうち「ページ見出し行
(ランニングヘッド)」に該当するノイズ件数と、実質的な問題件数を
歳入・歳出別に記録する。

見出し行の定義は layer2_general.RUNNING_HEAD_PAT と同一:
会計名トークン (一般会計/特別会計) と頁番号だけで構成される行。
パーサ側 (layer2_general.py / layer2_kashiwa.py) では今後このパターンに
一致する行を parse_problems に記録しない。
"""
import json
import glob
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RUNNING_HEAD_PAT = re.compile(
    r"^\s*(?:一般会計|特別会計)(?:\s*\d+)?"
    r"(?:\s*(?:一般会計|特別会計)(?:\s*\d+)?)*\s*$")

NOTE = ("2026-12-07 併記。parse_problems の元記録は無変更。"
        "heading_noise は頁見出し行（会計名＋頁番号のみで構成され、財政データを含まない行）で、"
        "パーサ側では今後 parse_problems に数えない。substantive が実質的な問題件数。")


def classify(items):
    noise = sum(1 for it in items if RUNNING_HEAD_PAT.match(it.get("text", "")))
    return {"total": len(items), "heading_noise": noise,
            "substantive": len(items) - noise}


def main():
    grand = {"total": 0, "heading_noise": 0, "substantive": 0}
    for path in sorted(glob.glob(os.path.join(BASE, "layer2", "FY2024-layer2_*.json"))):
        if path.endswith("_validation.json"):
            continue
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        pp = data.get("parse_problems", {})
        summary = {}
        tot = {"total": 0, "heading_noise": 0, "substantive": 0}
        for side in ("expenditure", "revenue"):
            c = classify(pp.get(side, []))
            summary[side] = c
            for k in tot:
                tot[k] += c[k]
        summary["total"] = tot
        summary["note"] = NOTE
        data["parse_problems_summary"] = summary
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
        for k in grand:
            grand[k] += tot[k]
        print(f"{data['municipality']}: total={tot['total']} "
              f"heading_noise={tot['heading_noise']} substantive={tot['substantive']}")
    print(f"GRAND: total={grand['total']} heading_noise={grand['heading_noise']} "
          f"substantive={grand['substantive']}")


if __name__ == "__main__":
    main()
