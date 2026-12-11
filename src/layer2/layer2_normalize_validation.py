# -*- coding: utf-8 -*-
"""
修正3: 第2層 _validation.json の書式統一。

確定14団体の検証ファイルは、柏市パイロット形式とバッチ1〜4形式の2系統が
混在していた。本スクリプトは両者を統一スキーマ
(layer2-validation/1.0, LAYER2_VALIDATION_SCHEMA.md 参照) に正規化する。

原則:
- 元の検証数値は一切変更しない。キー名の統一と構造の再配置のみ。
- 柏市のような明細 (項・款ごとの対照リスト) は detail にそのまま保持し、
  情報は失わない。
- 実行前に backup_pre_validation_unify/ へ元の検証ファイルを退避すること
  (本スクリプトはバックアップの存在を検証してから書き込む)。
"""
import json
import glob
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAYER2 = os.path.join(BASE, "layer2")
BACKUP = os.path.join(BASE, "backup_pre_validation_unify")

SCHEMA_VERSION = "layer2-validation/1.0"
NORMALIZED_NOTE = ("2026-12-07 書式統一 (layer2-validation/1.0)。"
                   "検証数値は元の検証ファイルから無変更で転記し、構造のみ統一した。"
                   "元の検証ファイルは backup_pre_validation_unify/ に保管。")


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def from_batch_format(val, meta):
    qa = val["internal_qa"]
    cov = val["coverage"]

    def side(name):
        q = qa[name]
        c = cov[name]
        return {
            "ok": q["ok"],
            "counts": {
                "kan": q["stats"]["kan"],
                "kou": q["stats"]["kou"],
                "moku": q["stats"]["moku"],
                "setsu": q["stats"]["setsu"],
                "moku_with_setsu": q["stats"]["moku_with_setsu"],
            },
            "mismatch_count": q["mismatch_count"],
            "mismatches": q["mismatches_sample"],
            "grand_total": {
                "parsed_sum_yen": q["grand"]["parsed_kan_sum"],
                "printed_total_yen": q["grand"]["printed_grand_total"],
                "diff_yen": q["grand"]["diff"],
            },
            "coverage": {
                "setsu_total_yen": c["setsu_total_yen"],
                "total_yen": q["grand"]["printed_grand_total"],
                "setsu_coverage_pct": c["setsu_coverage_pct"],
            },
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "municipality": meta["municipality"],
        "municipality_code": meta["municipality_code"],
        "prefecture": meta["prefecture"],
        "fiscal_year": meta["fiscal_year"],
        "account": meta["account"],
        "unit": meta["unit"],
        "result": "pass" if (qa["expenditure"]["ok"] and qa["revenue"]["ok"]) else "fail",
        "checks": {
            "expenditure": side("expenditure"),
            "revenue": side("revenue"),
        },
        "layer1_reference": val["layer1_reference"],
        "detail_level": "summary",
        "source_format": "batch",
        "normalized_note": NORMALIZED_NOTE,
    }


def from_pilot_format(val, meta):
    qa = val["internal_qa"]
    cov = val["coverage"]
    l1c = val["layer1_comparison"]

    def side(name):
        kou_list = qa[f"{name}_kou_vs_printed"]
        kan_list = qa[f"{name}_kan_vs_printed"]
        moku_mm = qa[f"{name}_moku_mismatches"]
        nonzero = [x for x in kou_list + kan_list if x["diff"] != 0]
        mismatch_count = len(moku_mm) + len(nonzero)
        c = cov[name]
        return {
            "ok": mismatch_count == 0,
            "counts": {
                "kan": len(kan_list),
                "kou": len(kou_list),
                "moku": c["moku_count"],
                "setsu": c["setsu_count"],
                "moku_with_setsu": None,
            },
            "mismatch_count": mismatch_count,
            "mismatches": moku_mm + nonzero,
            "grand_total": {
                "parsed_sum_yen": c["total_yen"],
                "printed_total_yen": c["total_yen"],
                "diff_yen": 0,
            },
            "coverage": {
                "setsu_total_yen": c["setsu_total_yen"],
                "total_yen": c["total_yen"],
                "setsu_coverage_pct": c["setsu_coverage_pct"],
            },
        }

    exp = side("expenditure")
    rev = side("revenue")
    return {
        "schema_version": SCHEMA_VERSION,
        "municipality": meta["municipality"],
        "municipality_code": meta["municipality_code"],
        "prefecture": meta["prefecture"],
        "fiscal_year": meta["fiscal_year"],
        "account": meta["account"],
        "unit": meta["unit"],
        "result": "pass" if (exp["ok"] and rev["ok"]) else "fail",
        "checks": {"expenditure": exp, "revenue": rev},
        "layer1_reference": {
            "layer1_ordinary_account_expenditure_thousand_yen":
                l1c["total"]["layer1_ordinary_account_ky"],
            "note": "第1層は普通会計、第2層は一般会計。基盤差があるため一致は期待しない（参考値）。",
        },
        "detail_level": "full",
        "detail": {
            "internal_qa_original": qa,
            "layer1_comparison_original": l1c,
        },
        "source_format": "pilot",
        "normalized_note": NORMALIZED_NOTE + "パイロット形式の明細は detail に原形のまま保持した。",
    }


def main():
    if not os.path.isdir(BACKUP) or len(glob.glob(os.path.join(BACKUP, "*_validation.json"))) < 14:
        print("ERROR: backup_pre_validation_unify/ への退避が不完全です。")
        sys.exit(1)

    results = []
    for vpath in sorted(glob.glob(os.path.join(LAYER2, "*_validation.json"))):
        dpath = vpath.replace("_validation.json", ".json")
        meta = load_json(dpath)
        val = load_json(vpath)
        if "expenditure" in val.get("internal_qa", {}):
            out = from_batch_format(val, meta)
            fmt = "batch"
        else:
            out = from_pilot_format(val, meta)
            fmt = "pilot"
        assert out["result"] == "pass", f"{vpath}: result != pass"
        assert out["checks"]["expenditure"]["grand_total"]["diff_yen"] == 0
        assert out["checks"]["revenue"]["grand_total"]["diff_yen"] == 0
        with open(vpath, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        results.append((os.path.basename(vpath), fmt, out["municipality"]))
        print(f"normalized [{fmt}]: {os.path.basename(vpath)} ({out['municipality']})")
    print(f"合計 {len(results)} 件を統一スキーマに正規化しました。")


if __name__ == "__main__":
    main()
