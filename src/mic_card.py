# -*- coding: utf-8 -*-
"""Tier-1 route integration: the last 7 missing municipalities, from
the MIC (総務省) 市町村決算カード per-prefecture workbooks
(https://www.soumu.go.jp/iken/zaisei/card.html -> card-22..card-25).

Background: these 7 had no usable source on the prefecture route
(partial files, uncorrected wrong-year links, "準備中") nor on their
own municipal sites. The MIC publishes the settlement cards
themselves, one workbook per prefecture per year, one sheet per
municipality — the same 決算カード layout as the Yamanashi round-2
workbooks, so round2.parse_kessan_card_sheet is reused.

Extraction discipline (same as the Nago tier-3 precedent): for every
workbook, one municipality that already has a shiryou-shu record is
extracted from the same file and must reproduce that record exactly
(all compared fields, both breakdowns). Only then are the target
sheets integrated.

Records carry source_tier=1 (MIC route) and document type 決算カード.
Fields the card does not carry (e.g. households) stay null, matching
the Yamanashi card records. Figures are transcribed as published;
no hand correction.

Downloads went through full_run.fetch (per-host gate) in
src/mic_card_fetch.py. Integration reuses full_run.finalize.
By Melnus."""
import json, os, sys, datetime, hashlib, shutil
import openpyxl

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr
from parse_xlsx import grid_openpyxl
from round2 import parse_kessan_card_sheet

CARD_DIR = os.path.join(BASE, 'sources_mic_card')
CARD_TOP = 'https://www.soumu.go.jp/iken/zaisei/card.html'

JOBS = [
    # (local file, mic url, page url, pref, year, targets, cross-check)
    ('FY2021_okinawa_card1.xlsx',
     'https://www.soumu.go.jp/main_content/000873441.xlsx',
     'https://www.soumu.go.jp/iken/zaisei/card-22.html',
     '沖縄県', 2021, ['伊是名村'], '名護市'),
    ('FY2022_nara_card1.xlsx',
     'https://www.soumu.go.jp/main_content/000937113.xlsx',
     'https://www.soumu.go.jp/iken/zaisei/card-23.html',
     '奈良県', 2022, ['山添村', '河合町'], '奈良市'),
    ('FY2022_kochi_card1.xlsx',
     'https://www.soumu.go.jp/main_content/000937145.xlsx',
     'https://www.soumu.go.jp/iken/zaisei/card-23.html',
     '高知県', 2022, ['大川村'], '高知市'),
    ('FY2023_nara_card1.xlsx',
     'https://www.soumu.go.jp/main_content/000998978.xlsx',
     'https://www.soumu.go.jp/iken/zaisei/card-24.html',
     '奈良県', 2023, ['三宅町'], '奈良市'),
    ('FY2023_kochi_card1.xlsx',
     'https://www.soumu.go.jp/main_content/000998998.xlsx',
     'https://www.soumu.go.jp/iken/zaisei/card-24.html',
     '高知県', 2023, ['大川村'], '高知市'),
    ('FY2024_hokkaido_card1.xlsx',
     'https://www.soumu.go.jp/main_content/001063946.xlsx',
     'https://www.soumu.go.jp/iken/zaisei/card-25.html',
     '北海道', 2024, ['赤井川村'], '札幌市'),
]

CMP_KEYS = ['total_revenue_thousand_yen', 'total_expenditure_thousand_yen',
            'real_balance_thousand_yen', 'standard_fiscal_scale_thousand_yen',
            'financial_capability_index', 'current_account_ratio',
            'real_debt_service_ratio', 'future_burden_ratio',
            'census_population', 'resident_population',
            'resident_population_reiwa_year', 'total_area_km2',
            'revenue_total_check_thousand_yen']

def find_sheet(wb, area):
    for name in wb.sheetnames:
        if name != '目次' and name.lstrip('0123456789') == area:
            return name
    return None

def diffs_against(card, exist):
    diffs = []
    for k in CMP_KEYS:
        if card.get(k) != exist.get(k):
            diffs.append(f'{k}: card={card.get(k)} vs record={exist.get(k)}')
    for sec in ('expenditure_by_nature', 'expenditure_by_purpose'):
        cd, ed = card.get(sec, {}), exist.get(sec, {})
        for k in sorted(set(cd) | set(ed)):
            if cd.get(k) != ed.get(k):
                diffs.append(f'{sec}.{k}: card={cd.get(k)} vs record={ed.get(k)}')
    return diffs

def load_existing(pref, year, area):
    path = os.path.join(BASE, 'data',
                        f'FY{year}-settlement_{fr.SLUG[pref]}.json')
    for r in json.load(open(path)):
        if r['area'] == area:
            return r
    raise KeyError(f'{pref} FY{year} {area} not found')

def main():
    state = {
        'pages': fr.load_state('pages.json', {}),
        'downloads': fr.load_state('downloads.json', {}),
        'parsed': fr.load_state('parsed.json', {}),
        'roster': fr.load_state('roster.json', {}),
        'stages': fr.load_state('stages.json', []),
    }
    before = json.load(open(os.path.join(BASE, 'index.json')))
    before_total = sum(y['records_total'] for y in before['years'].values())
    before_ok = sum(p['all_checks_ok'] for y in before['years'].values()
                    for p in y['prefectures'].values())
    print(f'before: {before_total} records, all_checks_ok {before_ok}', flush=True)

    bdir = os.path.join(BASE, 'backup_pre_mic_card')
    os.makedirs(bdir, exist_ok=True)
    for fn in ('index.json', 'exceptions.json', 'exceptions.md', 'manifest.json'):
        shutil.copy2(os.path.join(BASE, fn), os.path.join(bdir, fn))
    touched = {(p, y) for _, _, _, p, y, _, _ in JOBS}
    for pref, year in touched:
        fn = f'FY{year}-settlement_{fr.SLUG[pref]}.json'
        shutil.copy2(os.path.join(BASE, 'data', fn), os.path.join(bdir, fn))
    print(f'backup -> {bdir}', flush=True)

    results = []
    for fname, url, page_url, pref, year, targets, check_area in JOBS:
        path = os.path.join(CARD_DIR, fname)
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        # ---- cross-check against an existing shiryou-shu record ----
        csheet = find_sheet(wb, check_area)
        crec = parse_kessan_card_sheet(grid_openpyxl(wb[csheet]), csheet)
        exist = load_existing(pref, year, check_area)
        diffs = diffs_against(crec, exist)
        assert not diffs, f'{pref} FY{year} cross-check {check_area}: {diffs}'
        print(f'{pref} FY{year}: cross-check {check_area} == route record '
              f'(0 diffs over {len(CMP_KEYS)} fields + breakdowns)', flush=True)
        # ---- target records ----
        recs = []
        for area in targets:
            sheet = find_sheet(wb, area)
            assert sheet, f'{area} sheet missing in {fname}'
            rec = parse_kessan_card_sheet(grid_openpyxl(wb[sheet]), sheet)
            assert rec['declared_fiscal_year'] == year, (area, rec['declared_fiscal_year'])
            rec['prefecture'] = pref
            rw = year - 2018
            rec['source_tier'] = 1
            rec['source_document_type'] = '決算カード'
            rec['source_document_title'] = f'令和{rw}年度市町村決算カード（{pref}）'
            rec['format_note'] = (
                '財政状況資料集統一様式ではなく決算カード様式（総務省「市町村決算カード」'
                '県別ブックに全市町村シート別収録）。資料集にあって決算カードに無い項目はnull。')
            rec['source_note'] = (
                f'Tier-1 record built from the MIC (総務省) published '
                f'settlement card workbook for {pref} FY{year} '
                f'(sheet {sheet}), because neither the prefecture '
                f'route nor the municipal site carries a usable '
                f'source for this municipality/year. Figures '
                f'transcribed as published; no hand correction. '
                f'Cross-check: the same extraction applied to '
                f'{check_area} in the same workbook reproduces the '
                f'existing shiryou-shu record exactly (totals, all '
                f'breakdown rows, indicators).')
            rec['_source_url'] = url + '#' + sheet
            rec['_source_name'] = fname
            v = fr.validate(rec, 'excel_template')
            assert v['purpose_sum_ok'] and v['nature_sum_ok'] \
                and v['required_fields_ok'] and v['revenue_total_ok'], (area, v)
            recs.append(rec)
            results.append({'prefecture': pref, 'fiscal_year': year,
                            'area': area, 'sheet': sheet,
                            'cross_check': check_area,
                            'validation_local': v})
            print(f'  target {area}: built + locally validated {v}', flush=True)
        wb.close()
        state['downloads'][url] = {
            'path': path, 'status': 'ok', 'pref_hint': pref,
            'size': os.path.getsize(path),
            'note': 'tier1: MIC kessan card workbook (per-prefecture)'}
        state['parsed'][url] = {'records': recs, 'pref_hint': pref}
    fr.save_state('downloads.json', state['downloads'])
    fr.save_state('parsed.json', state['parsed'])

    index, exceptions = fr.finalize(state)
    fr.write_exceptions_md(exceptions, index)
    after_total = sum(y['records_total'] for y in index['years'].values())
    after_ok = sum(p['all_checks_ok'] for y in index['years'].values()
                   for p in y['prefectures'].values())
    print(f'after: {after_total} records (+{after_total - before_total}); '
          f'all_checks_ok {after_ok} (+{after_ok - before_ok}); '
          f'exceptions {len(exceptions)}', flush=True)

    # per pref-year delta must be exactly the target counts, nothing else
    expected_delta = {}
    for _, _, _, pref, year, targets, _ in JOBS:
        expected_delta[(pref, year)] = len(targets)
    for ystr, yinfo in index['years'].items():
        for pref, pinfo in yinfo['prefectures'].items():
            b = before['years'][ystr]['prefectures'][pref]['records']
            delta = pinfo['records'] - b
            want = expected_delta.get((pref, int(ystr)), 0)
            assert delta == want, (pref, ystr, delta, want)
    print('index deltas confined to the 6 target pref-years: OK', flush=True)

    integrated = []
    for r in results:
        data = json.load(open(os.path.join(
            BASE, 'data',
            f"FY{r['fiscal_year']}-settlement_{fr.SLUG[r['prefecture']]}.json")))
        mine = [x for x in data if x['area'] == r['area']]
        assert len(mine) == 1, (r, len(mine))
        r['record_validation'] = mine[0]['validation']
        r['municipality_code'] = mine[0].get('municipality_code')
        assert mine[0]['validation']['purpose_sum_ok'] \
            and mine[0]['validation']['nature_sum_ok'] \
            and mine[0]['validation']['required_fields_ok']
        integrated.append(r)
        print(f"integrated {r['prefecture']} {r['area']} FY{r['fiscal_year']}: "
              f"code={r['municipality_code']} validation={r['record_validation']}",
              flush=True)

    result = {
        'date': datetime.date.today().isoformat(),
        'route': {'tier': 1, 'provider': '総務省（MIC）',
                  'document_type': '決算カード',
                  'top_page': CARD_TOP,
                  'workbooks': [{'file': f, 'url': u, 'page': p,
                                 'md5': hashlib.md5(open(os.path.join(CARD_DIR, f), 'rb').read()).hexdigest(),
                                 'stored': f'sources_mic_card/{f}'}
                                for f, u, p, _, _, _, _ in JOBS]},
        'targets': integrated,
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705,
        'coverage_pct': round(after_total / 8705 * 100, 2),
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'exceptions_after': len(exceptions),
    }
    json.dump(result, open(os.path.join(BASE, 'mic_card_result.json'), 'w'),
              ensure_ascii=False, indent=1)

    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    manifest['mic_card_tier1'] = {
        'date': result['date'],
        'scope': ('Tier-1 (MIC) settlement-card route: the last 7 '
                  'missing municipalities (伊是名村FY2021、山添村・河合町'
                  'FY2022、大川村FY2022・FY2023、三宅町FY2023、'
                  '赤井川村FY2024), from the MIC per-prefecture '
                  '決算カード workbooks.'),
        'correction': ('round3_individual_check judged these 7 as '
                       'having no usable source; the MIC card route '
                       'had not been tried. Correction notes were '
                       'appended to round3_individual_check.md.'),
        'route': result['route'],
        'cross_checks': 'one existing-record municipality per workbook, 0 diffs each',
        'targets': [{k: r[k] for k in ('prefecture', 'fiscal_year', 'area',
                                        'municipality_code', 'record_validation')}
                     for r in integrated],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705, 'coverage_pct': result['coverage_pct'],
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'files': ['src/mic_card_fetch.py', 'src/mic_card_inspect.py',
                  'src/mic_card.py', 'mic_card_result.json',
                  'mic_card_plan.json', 'sources_mic_card/'],
        'backup': 'backup_pre_mic_card/',
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)
    print('manifest mic_card_tier1 appended; mic_card_result.json written',
          flush=True)

if __name__ == '__main__':
    main()
