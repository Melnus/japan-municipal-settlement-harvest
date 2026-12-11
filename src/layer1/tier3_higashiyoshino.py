# -*- coding: utf-8 -*-
"""Tier-3 route integration: Higashiyoshino Village FY2023.

Background: the Nara Prefecture route file for Higashiyoshino
FY2023 is a partial file (only the last three sheets), so no record
existed. The round-3 individual check found the village's
「普通会計決算に基づく財政状況の公表」 page in the sitemap but
could not confirm file links from it. A deeper individual round
(reached via the village site's own search) found that the page
lists the unified-template 財政状況資料集 Excel for every year,
including Reiwa 5 (FY2023). This script integrates that file,
already downloaded and verified at probe time.

The document is the regular 財政状況資料集 (unified MIC template);
only the acquisition route differs (village site). Integration
reuses full_run.finalize. By Melnus."""
import json, os, sys, datetime, hashlib, shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr
from parse_xlsx import parse_excel

SRC_DIR = os.path.join(BASE, 'sources_tier3', 'higashiyoshino')
XLSX_PATH = os.path.join(SRC_DIR, 'zai05-39higashiyoshino.xlsx')
FILE_URL = 'http://www.vill.higashiyoshino.nara.jp/life/wp-content/uploads/sites/2/2023/04/zai05-39higashiyoshino.xlsx'
PAGE_URL = 'https://vill.higashiyoshino.nara.jp/life/news/2023/p128/'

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

    bdir = os.path.join(BASE, 'backup_pre_tier3_higashiyoshino')
    os.makedirs(bdir, exist_ok=True)
    for fn in ('index.json', 'exceptions.json', 'exceptions.md', 'manifest.json'):
        shutil.copy2(os.path.join(BASE, fn), os.path.join(bdir, fn))
    shutil.copy2(os.path.join(BASE, 'data', 'FY2023-settlement_nara.json'),
                 os.path.join(bdir, 'FY2023-settlement_nara.json'))
    print(f'backup -> {bdir}', flush=True)

    assert os.path.exists(XLSX_PATH) and os.path.getsize(XLSX_PATH) > 0
    md5 = hashlib.md5(open(XLSX_PATH, 'rb').read()).hexdigest()
    print(f'xlsx md5 {md5}, size {os.path.getsize(XLSX_PATH)}', flush=True)

    rec = parse_excel(XLSX_PATH)
    print('declared_fiscal_year:', rec.get('declared_fiscal_year'), flush=True)
    print('prefecture:', rec.get('prefecture'), '| area:', rec.get('area'), flush=True)
    assert rec.get('declared_fiscal_year') == 2023
    assert fr.norm_name(rec.get('prefecture') or '') == '奈良県'
    assert fr.norm_name(rec.get('area') or '') == '東吉野村'
    v = fr.validate(rec, 'excel_template')
    print('local validation:', v, flush=True)
    assert v['purpose_sum_ok'] and v['nature_sum_ok'] and v['required_fields_ok'], v
    assert v['revenue_total_ok'] in (True, None), v

    rec['source_tier'] = 3
    rec['source_document_type'] = '財政状況資料集'
    rec['source_note'] = (
        'Document is the regular unified-template Zaisei Joukyou '
        'Shiryoushu (MIC format) for Higashiyoshino Village FY2023, '
        'obtained via the tier-3 route (the village\'s own site), '
        'because the Nara Prefecture route file is partial (last '
        'three sheets only). Listed on the village\'s fiscal '
        'publication page (普通会計決算に基づく財政状況の公表), '
        'which the round-3 individual check had located in the '
        'sitemap but whose file links it could not confirm; a '
        'deeper individual round reached the page via the village '
        'site search and confirmed the link. Figures transcribed '
        'as published; no hand correction.')
    rec['_source_url'] = FILE_URL
    rec['_source_name'] = 'zai05-39higashiyoshino.xlsx'

    state['downloads'][FILE_URL] = {
        'path': XLSX_PATH, 'status': 'ok', 'pref_hint': '奈良県',
        'size': os.path.getsize(XLSX_PATH),
        'note': 'tier3 route: village-site direct file; document is the '
                'regular unified-template shiryou-shu'}
    state['parsed'][FILE_URL] = {'records': [rec], 'pref_hint': '奈良県'}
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

    data = json.load(open(os.path.join(BASE, 'data', 'FY2023-settlement_nara.json')))
    mine = [r for r in data if r['area'] == '東吉野村']
    assert len(mine) == 1, len(mine)
    print('integrated record validation:', mine[0]['validation'], flush=True)
    print('municipality_code:', mine[0].get('municipality_code'), flush=True)

    result = {
        'date': datetime.date.today().isoformat(),
        'target': {'prefecture': '奈良県', 'municipality': '東吉野村',
                   'fiscal_year': 2023},
        'source': {
            'route_tier': 3, 'document_type': '財政状況資料集',
            'page_url': PAGE_URL, 'file_url': FILE_URL,
            'stored_file': 'sources_tier3/higashiyoshino/zai05-39higashiyoshino.xlsx',
            'md5': md5, 'size': os.path.getsize(XLSX_PATH),
        },
        'record': mine[0],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705,
        'coverage_pct': round(after_total / 8705 * 100, 2),
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'exceptions_after': len(exceptions),
    }
    json.dump(result, open(os.path.join(BASE, 'tier3_higashiyoshino_result.json'), 'w'),
              ensure_ascii=False, indent=1)

    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    manifest['tier3_higashiyoshino_fy2023'] = {
        'date': result['date'],
        'scope': ('Single tier-3-route record: Higashiyoshino '
                  'Village FY2023, from the village-published '
                  'unified-template shiryou-shu Excel, because the '
                  'Nara Prefecture route file is partial.'),
        'correction': ('round3_individual_check located the '
                       'village publication page but could not '
                       'confirm its file links; the links do exist '
                       '(all years). A correction note was appended '
                       'to round3_individual_check.md.'),
        'source': result['source'],
        'validation': mine[0]['validation'],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705, 'coverage_pct': result['coverage_pct'],
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'files': ['src/tier3_higashiyoshino.py',
                  'tier3_higashiyoshino_result.json',
                  'sources_tier3/higashiyoshino/'],
        'backup': 'backup_pre_tier3_higashiyoshino/',
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)
    print('manifest tier3_higashiyoshino_fy2023 appended', flush=True)

if __name__ == '__main__':
    main()
