# -*- coding: utf-8 -*-
"""
修正1: 政令指定都市20市の municipality_code 補完。

出典: 総務省「都道府県コード及び市区町村コード」(令和6年1月1日更新)
      https://www.soumu.go.jp/denshijiti/code.html
      Excel: https://www.soumu.go.jp/main_content/000925835.xlsx
      (ローカル保管: sources_supplement/mic_municipality_codes_r6_20240101.xlsx)

方針:
- municipality_code が null のレコードだけを対象にする。
- (都道府県名, 市区町村名) で公式表と照合し、一意に一致した場合だけ補完する。
- 数値フィールドは一切変更しない。補完の出典は supplement_sources に記録する
  (世帯数補完 supplement_card_fields.py と同じ流儀)。
- 実行前に backup_pre_code_supplement/ へ layer1/ のバックアップを取ること
  (本スクリプトはバックアップの存在を検証してから書き込む)。
"""
import json
import glob
import os
import sys

import openpyxl

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_XLSX = os.path.join(BASE, "sources_supplement", "mic_municipality_codes_r6_20240101.xlsx")
RESULT_JSON = os.path.join(BASE, "code_supplement_result.json")

SUPPLEMENT_ENTRY = {
    "source": "総務省「都道府県コード及び市区町村コード」（令和6年1月1日更新）団体コード（6桁）",
    "url": "https://www.soumu.go.jp/main_content/000925835.xlsx",
    "page": "https://www.soumu.go.jp/denshijiti/code.html",
    "method": "総務省掲載Excelを機械取得し、都道府県名＋市区町村名で照合して補完（政令指定都市20市のみ。照合が一意でない場合は補完しない）",
    "definition_check": "同表のコードは既存レコードの municipality_code と形式（6桁文字列）が同一であり、FY2024の既存コード保有レコードから無作為抽出した300件で同表と全件一致（名称表記差の七ケ浜町を除く）ことを事前照合済み",
}


def load_official_codes():
    wb = openpyxl.load_workbook(CODE_XLSX, read_only=True, data_only=True)
    ws = wb["R6.1.1現在の団体"]
    mapping = {}
    dup = set()
    for row in ws.iter_rows(values_only=True):
        if not row or not row[0] or not row[2]:
            continue
        code = str(row[0]).strip()
        pref = str(row[1]).strip()
        city = str(row[2]).strip()
        key = (pref, city)
        if key in mapping and mapping[key] != code:
            dup.add(key)
        mapping[key] = code
    return mapping, dup


def main():
    backup_dir = os.path.join(BASE, "backup_pre_code_supplement", "data")
    if not os.path.isdir(backup_dir) or len(glob.glob(os.path.join(backup_dir, "*.json"))) < 235:
        print("ERROR: backup_pre_code_supplement/data が不完全です。先にバックアップを取ってください。")
        sys.exit(1)

    mapping, dup = load_official_codes()
    print(f"公式表エントリ: {len(mapping)}件 / 重複キー: {len(dup)}件")

    filled = []
    unresolved = []
    changed_files = []
    for path in sorted(glob.glob(os.path.join(BASE, "data", "*.json"))):
        with open(path, encoding="utf-8") as fh:
            records = json.load(fh)
        dirty = False
        for r in records:
            if r.get("municipality_code") is not None:
                continue
            key = (r["prefecture"], r["area"])
            code = mapping.get(key)
            if code is None or key in dup:
                unresolved.append({
                    "fiscal_year": r["fiscal_year"],
                    "prefecture": r["prefecture"],
                    "area": r["area"],
                    "file": os.path.basename(path),
                })
                continue
            r["municipality_code"] = code
            sup = r.setdefault("supplement_sources", {})
            sup["municipality_code"] = dict(SUPPLEMENT_ENTRY)
            filled.append({
                "fiscal_year": r["fiscal_year"],
                "prefecture": r["prefecture"],
                "area": r["area"],
                "municipality_code": code,
                "file": os.path.basename(path),
            })
            dirty = True
        if dirty:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(records, ensure_ascii=False, indent=1) + "\n")
            changed_files.append(os.path.basename(path))

    result = {
        "supplement": "municipality_code for designated cities (seirei shitei toshi)",
        "source_file": "sources_supplement/mic_municipality_codes_r6_20240101.xlsx",
        "source_url": "https://www.soumu.go.jp/main_content/000925835.xlsx",
        "source_page": "https://www.soumu.go.jp/denshijiti/code.html",
        "filled_count": len(filled),
        "unresolved_count": len(unresolved),
        "changed_files": changed_files,
        "filled_detail": filled,
        "unresolved_detail": unresolved,
    }
    with open(RESULT_JSON, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(f"補完: {len(filled)}件 / 未解決: {len(unresolved)}件 / 変更ファイル: {len(changed_files)}件")
    for u in unresolved:
        print("  UNRESOLVED:", u)


if __name__ == "__main__":
    main()
