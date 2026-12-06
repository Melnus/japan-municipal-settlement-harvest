# -*- coding: utf-8 -*-
"""Tier-3 route integration: Betsukai Town FY2024.

Background: the Hokkaido (HARP) route file for Betsukai FY2024 is
a partial file (only the last three sheets), so no record existed.
The round-3 individual check concluded the town site carried only
financial statements and diagnosis tables. That was a miss: the
town's fiscal publication page （財政状況の公表） lists the
unified-template 財政状況資料集 Excel for every year, including
Reiwa 6 (FY2024). A deeper individual round found it.

The document is the regular 財政状況資料集 (unified MIC template);
only the acquisition route differs (town site). Totals also match
the figures MAFF republishes from the MIC FY2024 settlement survey
(37,348,203 / 36,903,558 thousand yen). Integration reuses
full_run.finalize. By Melnus."""
import json, os, sys, datetime, hashlib, shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr
from parse_xlsx import parse_excel

SRC_DIR = os.path.join(BASE, 'sources_tier3', 'betsukai')
XLSX_PATH = os.path.join(SRC_DIR, 'R6zaiseizyoukyuosiryousyuu.xlsx')
FILE_URL = 'https://www.betsukai.jp/resources/output/contents/file/release/675/87133/R6zaiseizyoukyuosiryousyuu.xlsx'
PAGE_URL = 'https://www.betsukai.jp/gyosei/seisaku/zaisei/jokyo/'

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

    bdir = os.path.join(BASE, 'backup_pre_tier3_betsukai')
    os.makedirs(bdir, exist_ok=True)
    for fn in ('index.json', 'exceptions.json', 'exceptions.md', 'manifest.json'):
        shutil.copy2(os.path.join(BASE, fn), os.path.join(bdir, fn))
    shutil.copy2(os.path.join(BASE, 'data', 'FY2024-settlement_hokkaido.json'),
                 os.path.join(bdir, 'FY2024-settlement_hokkaido.json'))
    print(f'backup -> {bdir}', flush=True)

    assert os.path.exists(XLSX_PATH) and os.path.getsize(XLSX_PATH) > 0
    md5 = hashlib.md5(open(XLSX_PATH, 'rb').read()).hexdigest()
    print(f'xlsx md5 {md5}, size {os.path.getsize(XLSX_PATH)}', flush=True)

    rec = parse_excel(XLSX_PATH)
    print('declared_fiscal_year:', rec.get('declared_fiscal_year'), flush=True)
    print('prefecture:', rec.get('prefecture'), '| area:', rec.get('area'), flush=True)
    assert rec.get('declared_fiscal_year') == 2024
    assert fr.norm_name(rec.get('prefecture') or '') == '北海道'
    assert fr.norm_name(rec.get('area') or '') == '別海町'
    v = fr.validate(rec, 'excel_template')
    print('local validation:', v, flush=True)
    assert v['purpose_sum_ok'] and v['nature_sum_ok'] and v['required_fields_ok'], v
    assert v['revenue_total_ok'] in (True, None), v

    rec['source_tier'] = 3
    rec['source_document_type'] = '財政状況資料集'
    rec['source_note'] = (
        'Document is the regular unified-template Zaisei Joukyou '
        'Shiryoushu (MIC format) for Betsukai Town FY2024, obtained '
        'via the tier-3 route (the town\'s own site), because the '
        'Hokkaido (HARP) route file is partial (last three sheets '
        'only). Listed on the town\'s fiscal publication page '
        '(財政状況の公表), which the round-3 individual check did '
        'not reach (it reported only financial statements and '
        'diagnosis tables). Figures transcribed as published; no '
        'hand correction.')
    rec['_source_url'] = FILE_URL
    rec['_source_name'] = 'R6zaiseizyoukyuosiryousyuu.xlsx'

    state['downloads'][FILE_URL] = {
        'path': XLSX_PATH, 'status': 'ok', 'pref_hint': '北海道',
        'size': os.path.getsize(XLSX_PATH),
        'note': 'tier3 route: town-site direct file; document is the '
                'regular unified-template shiryou-shu'}
    state['parsed'][FILE_URL] = {'records': [rec], 'pref_hint': '北海道'}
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

    data = json.load(open(os.path.join(BASE, 'data', 'FY2024-settlement_hokkaido.json')))
    mine = [r for r in data if r['area'] == '別海町']
    assert len(mine) == 1, len(mine)
    print('integrated record validation:', mine[0]['validation'], flush=True)
    print('municipality_code:', mine[0].get('municipality_code'), flush=True)

    result = {
        'date': datetime.date.today().isoformat(),
        'target': {'prefecture': '北海道', 'municipality': '別海町',
                   'fiscal_year': 2024},
        'source': {
            'route_tier': 3, 'document_type': '財政状況資料集',
            'page_url': PAGE_URL, 'file_url': FILE_URL,
            'stored_file': 'sources_tier3/betsukai/R6zaiseizyoukyuosiryousyuu.xlsx',
            'md5': md5, 'size': os.path.getsize(XLSX_PATH),
        },
        'record': mine[0],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705,
        'coverage_pct': round(after_total / 8705 * 100, 2),
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'exceptions_after': len(exceptions),
    }
    json.dump(result, open(os.path.join(BASE, 'tier3_betsukai_result.json'), 'w'),
              ensure_ascii=False, indent=1)

    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    manifest['tier3_betsukai_fy2024'] = {
        'date': result['date'],
        'scope': ('Single tier-3-route record: Betsukai Town FY2024, '
                  'from the town-published unified-template '
                  'shiryou-shu Excel, because the Hokkaido (HARP) '
                  'route file is partial.'),
        'correction': ('round3_individual_check judged Betsukai as '
                       'publishing no shiryou-shu; the town fiscal '
                       'publication page lists the Excel for every '
                       'year. A correction note was appended to '
                       'round3_individual_check.md.'),
        'source': result['source'],
        'validation': mine[0]['validation'],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705, 'coverage_pct': result['coverage_pct'],
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'files': ['src/tier3_betsukai.py', 'tier3_betsukai_result.json',
                  'sources_tier3/betsukai/'],
        'backup': 'backup_pre_tier3_betsukai/',
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)
    print('manifest tier3_betsukai_fy2024 appended', flush=True)

if __name__ == '__main__':
    main()
