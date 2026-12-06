# -*- coding: utf-8 -*-
"""Tier-3 route integration: Edogawa City (ward) FY2024.

Background: the Tokyo Metropolitan Government route file for Edogawa
FY2024 returned HTTP 404, so no record existed. The earlier
individual check (round3_individual_check) concluded the ward site
carried no 財政状況資料集, but that was a miss: the ward's own
「財政状況資料集」 page lists the Reiwa-6 (FY2024) unified-template
Excel directly. This script downloads that file from the ward site,
parses it with the standard template parser, and integrates it.

The document itself is the regular 財政状況資料集 (unified MIC
template); only the acquisition route differs (ward site instead of
the metropolitan route). The record meta records both facts.

Downloads go through full_run.fetch (per-host gate: 1 concurrent
connection, >=1.1s between request starts, retries <=2).
Integration reuses full_run.finalize. By Melnus."""
import json, os, sys, datetime, hashlib, shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr
from parse_xlsx import parse_excel

SRC_DIR = os.path.join(BASE, 'sources_tier3', 'edogawa')
os.makedirs(SRC_DIR, exist_ok=True)
XLSX_PATH = os.path.join(SRC_DIR, 'r6zaiseijokyoshiryoshu.xlsx')
FILE_URL = 'https://www.city.edogawa.tokyo.jp/documents/265/r6zaiseijokyoshiryoshu.xlsx'
PAGE_URL = 'https://www.city.edogawa.tokyo.jp/e002/kuseijoho/zaisei/zaiseijokyo/zaiseijoukyoushiryou.html'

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

    bdir = os.path.join(BASE, 'backup_pre_tier3_edogawa')
    os.makedirs(bdir, exist_ok=True)
    for fn in ('index.json', 'exceptions.json', 'exceptions.md', 'manifest.json'):
        shutil.copy2(os.path.join(BASE, fn), os.path.join(bdir, fn))
    shutil.copy2(os.path.join(BASE, 'data', 'FY2024-settlement_tokyo.json'),
                 os.path.join(bdir, 'FY2024-settlement_tokyo.json'))
    print(f'backup -> {bdir}', flush=True)

    # ---- download (normal route, politeness gate applies) ----
    if not (os.path.exists(XLSX_PATH) and os.path.getsize(XLSX_PATH) > 0):
        status, content, err = fr.fetch(FILE_URL, binary=True)
        if content is None:
            raise RuntimeError(f'Edogawa xlsx download failed: {err}')
        with open(XLSX_PATH, 'wb') as f:
            f.write(content)
        print(f'downloaded {len(content)} bytes', flush=True)
    md5 = hashlib.md5(open(XLSX_PATH, 'rb').read()).hexdigest()
    print(f'xlsx md5 {md5}, size {os.path.getsize(XLSX_PATH)}', flush=True)

    # ---- parse & verify identity ----
    rec = parse_excel(XLSX_PATH)
    print('declared_fiscal_year:', rec.get('declared_fiscal_year'), flush=True)
    print('prefecture:', rec.get('prefecture'), '| area:', rec.get('area'), flush=True)
    assert rec.get('declared_fiscal_year') == 2024, rec.get('declared_fiscal_year')
    assert fr.norm_name(rec.get('prefecture') or '') == '東京都', rec.get('prefecture')
    assert fr.norm_name(rec.get('area') or '') == '江戸川区', rec.get('area')

    v = fr.validate(rec, 'excel_template')
    print('local validation:', v, flush=True)
    assert v['purpose_sum_ok'] and v['nature_sum_ok'] and v['required_fields_ok'], v
    assert v['revenue_total_ok'] in (True, None), v

    # ---- provenance meta (survives finalize: non-underscore keys) ----
    rec['source_tier'] = 3
    rec['source_document_type'] = '財政状況資料集'
    rec['source_note'] = (
        'Document is the regular unified-template Zaisei Joukyou '
        'Shiryoushu (MIC format) for Edogawa City FY2024, obtained '
        'via the tier-3 route (the ward\'s own site) because the '
        'Tokyo Metropolitan Government route file for Edogawa '
        'FY2024 returned HTTP 404. Listed on the ward\'s '
        'Zaisei Joukyou Shiryoushu page as the Reiwa-6 Excel '
        '(573 KB). Figures transcribed as published; no hand '
        'correction.')
    rec['_source_url'] = FILE_URL
    rec['_source_name'] = 'r6zaiseijokyoshiryoshu.xlsx'

    state['downloads'][FILE_URL] = {
        'path': XLSX_PATH, 'status': 'ok', 'pref_hint': '東京都',
        'size': os.path.getsize(XLSX_PATH),
        'note': 'tier3 route: ward-site direct file; document is the '
                'regular unified-template shiryou-shu'}
    state['parsed'][FILE_URL] = {'records': [rec], 'pref_hint': '東京都'}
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

    data = json.load(open(os.path.join(BASE, 'data', 'FY2024-settlement_tokyo.json')))
    mine = [r for r in data if r['area'] == '江戸川区']
    assert len(mine) == 1, len(mine)
    print('integrated record validation:', mine[0]['validation'], flush=True)
    print('municipality_code:', mine[0].get('municipality_code'), flush=True)
    tokyo_exc = [e for e in exceptions
                 if e['prefecture'] == '東京都' and e.get('fiscal_year') == 2024]
    print('remaining Tokyo FY2024 exceptions:', tokyo_exc, flush=True)

    result = {
        'date': datetime.date.today().isoformat(),
        'target': {'prefecture': '東京都', 'municipality': '江戸川区',
                   'fiscal_year': 2024},
        'source': {
            'route_tier': 3, 'document_type': '財政状況資料集',
            'page_url': PAGE_URL, 'file_url': FILE_URL,
            'stored_file': 'sources_tier3/edogawa/r6zaiseijokyoshiryoshu.xlsx',
            'md5': md5, 'size': os.path.getsize(XLSX_PATH),
        },
        'record': mine[0],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705,
        'coverage_pct': round(after_total / 8705 * 100, 2),
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'exceptions_after': len(exceptions),
    }
    json.dump(result, open(os.path.join(BASE, 'tier3_edogawa_result.json'), 'w'),
              ensure_ascii=False, indent=1)

    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    manifest['tier3_edogawa_fy2024'] = {
        'date': result['date'],
        'scope': ('Single tier-3-route record: Edogawa City FY2024, '
                  'from the ward-published unified-template '
                  'shiryou-shu Excel, because the Tokyo Metropolitan '
                  'Government route file returned HTTP 404.'),
        'correction': ('round3_individual_check judged Edogawa as '
                       'having no shiryou-shu on its own site; that '
                       'was a miss (the ward page lists the file '
                       'directly). A correction note was appended to '
                       'round3_individual_check.md.'),
        'source': result['source'],
        'validation': mine[0]['validation'],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705, 'coverage_pct': result['coverage_pct'],
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'files': ['src/tier3_edogawa.py', 'tier3_edogawa_result.json',
                  'sources_tier3/edogawa/'],
        'backup': 'backup_pre_tier3_edogawa/',
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)
    print('manifest tier3_edogawa_fy2024 appended; '
          'tier3_edogawa_result.json written', flush=True)

if __name__ == '__main__':
    main()
