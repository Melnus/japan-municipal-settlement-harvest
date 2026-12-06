# -*- coding: utf-8 -*-
"""Supplement missing fields of settlement-card-sourced records.

Targets the 143 records whose source is a settlement card (決算カード:
Yamanashi prefecture workbooks, Nago city card, MIC per-prefecture card
workbooks). Two fields are largely null in that group:

1. households -- The unified-template (shiryou-shu) records carry the
   2020 Census total households (総世帯数). Verified before filling:
   for all 1,693 municipalities where a shiryou-shu record exists, its
   households value equals the 総世帯数 column of the 2020 Census
   Basic Complete Tabulation Table 1-1 (MIC Statistics Bureau, via
   e-Stat) exactly (1,693/1,693). Card records are therefore filled
   from the same table, joined by municipality code.

2. future_burden_ratio -- Checked against the MIC official per-year
   tables "令和X年度の決算に基づく健全化判断比率及び資金不足比率の概要"
   (官報告示, soumu.go.jp). Cross-check over all 8,705 records:
   4,351 numeric values in the dataset match the MIC tables exactly,
   4,318 nulls correspond to "-" (not calculated: no future burden)
   in the MIC tables, zero conflicts. All 89 card-group nulls are "-"
   in the MIC tables, i.e. genuinely not calculated, so per the
   dataset convention they stay null and nothing is filled.

Filled values are marked per record under "supplement_sources" so
card-original values and supplemented values stay distinguishable.

By Melnus.
"""
import json, os, shutil, sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE, 'sources_supplement')
CENSUS_XLSX = os.path.join(SRC_DIR, 'census2020_table1-1_estat.xlsx')
CENSUS_URL = ('https://www.e-stat.go.jp/stat-search/file-download'
              '?statInfId=000032142402&fileKind=0')
CENSUS_PAGE = ('https://www.e-stat.go.jp/stat-search/files?page=1&layout=datalist'
               '&cycle=0&toukei=00200521&tstat=000001136464&tclass3val=0'
               '&stat_infid=000032142402')
MIC_FBR = {
    2020: ('https://www.soumu.go.jp/main_content/000802550.xls', 'fy2020'),
    2021: ('https://www.soumu.go.jp/main_content/000885693.xls', 'fy2021'),
    2022: ('https://www.soumu.go.jp/main_content/000941189.xls', 'fy2022'),
    2023: ('https://www.soumu.go.jp/main_content/001001455.xlsx', 'fy2023'),
    2024: ('https://www.soumu.go.jp/main_content/001060123.xlsx', 'fy2024'),
}


def load_census():
    import openpyxl
    wb = openpyxl.load_workbook(CENSUS_XLSX, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    census = {}
    for row in ws.iter_rows(min_row=16, values_only=True):
        code = row[5]
        if code is None:
            continue
        code = str(code).zfill(5)
        try:
            pop = int(row[7]); tot = int(row[16])
        except (TypeError, ValueError):
            continue
        name = str(row[6])
        if code in census and '旧' not in census[code][2] and '旧' in name:
            continue
        if code not in census or '旧' in census[code][2]:
            census[code] = (tot, pop, name)
    return census


def is_card(r):
    return ('決算カード' in str(r.get('source_format') or '')
            or r.get('source_document_type') == '決算カード')


def main():
    census = load_census()
    print('census municipalities loaded:', len(census))

    data_dir = os.path.join(BASE, 'data')
    backup_dir = os.path.join(BASE, 'backup_pre_supplement')
    os.makedirs(backup_dir, exist_ok=True)

    filled, pop_mismatch, no_census = [], [], []
    files_changed = set()
    for fn in sorted(os.listdir(data_dir)):
        if not fn.endswith('.json'):
            continue
        path = os.path.join(data_dir, fn)
        data = json.load(open(path))
        recs = data['records'] if isinstance(data, dict) else data
        changed = False
        for r in recs:
            if not is_card(r) or r.get('households') is not None:
                continue
            code5 = str(r.get('municipality_code') or '')[:5]
            if code5 not in census:
                no_census.append((r['prefecture'], r['area'], r['fiscal_year']))
                continue
            tot, pop, _name = census[code5]
            if r.get('census_population') is not None and r['census_population'] != pop:
                pop_mismatch.append((r['prefecture'], r['area'], r['fiscal_year'],
                                     r['census_population'], pop))
                continue
            r['households'] = tot
            sup = r.setdefault('supplement_sources', {})
            sup['households'] = {
                'source': '令和2年国勢調査 人口等基本集計 第1-1表（総務省統計局）総世帯数',
                'url': CENSUS_URL,
                'page': CENSUS_PAGE,
                'method': 'e-Stat掲載Excelを機械取得し団体コード（5桁）で結合',
                'definition_check': ('資料集組の全1,693団体で households が同表の'
                                     '総世帯数と完全一致することを事前照合済み'),
            }
            filled.append((r['prefecture'], r['area'], r['fiscal_year'], tot))
            changed = True
        if changed:
            shutil.copy2(path, os.path.join(backup_dir, fn))
            json.dump(data, open(path, 'w'), ensure_ascii=False, indent=1)
            files_changed.add(fn)
    print('households filled:', len(filled))
    print('population mismatch (skipped):', pop_mismatch)
    print('no census row (skipped):', no_census)
    print('files changed:', sorted(files_changed))

    result = {
        'households_filled': len(filled),
        'households_filled_detail': [
            {'prefecture': p, 'area': a, 'fiscal_year': y, 'households': v}
            for p, a, y, v in filled],
        'households_skipped_population_mismatch': [
            {'prefecture': p, 'area': a, 'fiscal_year': y,
             'record_census_population': rp, 'census2020_population': cp}
            for p, a, y, rp, cp in pop_mismatch],
        'households_skipped_no_census_row': [
            {'prefecture': p, 'area': a, 'fiscal_year': y} for p, a, y in no_census],
        'files_changed': sorted(files_changed),
    }
    json.dump(result, open(os.path.join(BASE, 'supplement_result.json'), 'w'),
              ensure_ascii=False, indent=1)
    return result


if __name__ == '__main__':
    main()
