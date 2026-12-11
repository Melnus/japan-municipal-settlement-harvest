# -*- coding: utf-8 -*-
"""Inspect MIC card workbooks: parse target sheets and one cross-check
sheet per workbook with the Yamanashi kessan-card parser (round2.py),
and diff the cross-check against the existing shiryou-shu record.
Read-only inspection; no state changes. By Melnus."""
import json, os, sys
import openpyxl

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
from parse_xlsx import grid_openpyxl
from round2 import parse_kessan_card_sheet

CARD = os.path.join(BASE, 'sources_mic_card')
JOBS = [
    # (file, pref, year, target areas, cross-check area)
    ('FY2021_okinawa_card1.xlsx', '沖縄県', 2021, ['伊是名村'], '名護市'),
    ('FY2022_nara_card1.xlsx', '奈良県', 2022, ['山添村', '河合町'], '奈良市'),
    ('FY2022_kochi_card1.xlsx', '高知県', 2022, ['大川村'], '高知市'),
    ('FY2023_nara_card1.xlsx', '奈良県', 2023, ['三宅町'], '奈良市'),
    ('FY2023_kochi_card1.xlsx', '高知県', 2023, ['大川村'], '高知市'),
    ('FY2024_hokkaido_card1.xlsx', '北海道', 2024, [], '札幌市'),
    ('FY2024_hokkaido_card2.xlsx', '北海道', 2024, ['赤井川村'], None),
]

def find_sheet(wb, area):
    for name in wb.sheetnames:
        if name == '目次':
            continue
        bare = name.lstrip('0123456789')
        if bare == area:
            return name
    return None

def load_existing(pref_slug, year, area):
    path = os.path.join(BASE, 'data', f'FY{year}-settlement_{pref_slug}.json')
    for r in json.load(open(path)):
        if r['area'] == area:
            return r
    return None

CMP_KEYS = ['total_revenue_thousand_yen', 'total_expenditure_thousand_yen',
            'real_balance_thousand_yen', 'standard_fiscal_scale_thousand_yen',
            'financial_capability_index', 'current_account_ratio',
            'real_debt_service_ratio', 'future_burden_ratio',
            'census_population', 'resident_population',
            'resident_population_reiwa_year', 'total_area_km2',
            'revenue_total_check_thousand_yen']

def diff_rec(card, exist, label):
    diffs = []
    for k in CMP_KEYS:
        cv, ev = card.get(k), exist.get(k)
        if cv != ev:
            diffs.append(f'{k}: card={cv} vs record={ev}')
    for sec in ('expenditure_by_nature', 'expenditure_by_purpose'):
        cd, ed = card.get(sec, {}), exist.get(sec, {})
        for k in sorted(set(cd) | set(ed)):
            if cd.get(k) != ed.get(k):
                diffs.append(f'{sec}.{k}: card={cd.get(k)} vs record={ed.get(k)}')
    print(f'  [{label}] diffs: {len(diffs)}')
    for d in diffs:
        print('    ', d)
    return diffs

SLUG = {'沖縄県': 'okinawa', '奈良県': 'nara', '高知県': 'kochi', '北海道': 'hokkaido'}

def main():
    for fname, pref, year, targets, check_area in JOBS:
        path = os.path.join(CARD, fname)
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        print(f'=== {fname} ({pref} FY{year}) ===')
        if check_area:
            sname = find_sheet(wb, check_area)
            rec = parse_kessan_card_sheet(grid_openpyxl(wb[sname]), sname)
            exist = load_existing(SLUG[pref], year, check_area)
            print(f'  cross-check {check_area} (sheet {sname}): '
                  f'card year={rec["declared_fiscal_year"]}')
            diff_rec(rec, exist, check_area)
        for area in targets:
            sname = find_sheet(wb, area)
            if sname is None:
                print(f'  TARGET {area}: SHEET NOT FOUND')
                continue
            rec = parse_kessan_card_sheet(grid_openpyxl(wb[sname]), sname)
            nat = sum(v for v in rec['expenditure_by_nature'].values() if v is not None)
            pur = sum(v for v in rec['expenditure_by_purpose'].values() if v is not None)
            tot = rec['total_expenditure_thousand_yen']
            print(f'  TARGET {area} (sheet {sname}): year={rec["declared_fiscal_year"]} '
                  f'rev={rec["total_revenue_thousand_yen"]} exp={tot} '
                  f'nature_sum={nat} (ok={nat == tot}) purpose_sum={pur} (ok={pur == tot}) '
                  f'rev_check={rec["revenue_total_check_thousand_yen"]} '
                  f'res_pop={rec["resident_population"]} census={rec["census_population"]}')
        wb.close()

if __name__ == '__main__':
    main()
