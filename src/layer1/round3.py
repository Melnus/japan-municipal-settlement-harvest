# -*- coding: utf-8 -*-
"""Round-3 exception handling for the nationwide settlement harvest.

Scope (feasibility: round3_feasibility.md):
1. A-judgment 16 missing records: alternative xlsx x12, original-link
   retry x2 (羽咋市FY2020, 泰阜村FY2023), cache reparse x2
   (砥部町FY2021 sheet-name variant, 八雲町FY2024 zip member).
   Every fetched file is verified (declared fiscal year + prefecture +
   municipality must match the target); mismatches are NOT integrated
   and are recorded as exceptions with the reason.
2. B-judgment 4 records attempted: 朝来市FY2021 / 猿払村FY2024 (PDF
   route), 小鹿野町FY2022 (.xlsb via LibreOffice conversion),
   鳥取市FY2024 (WAF retry). Failures stay in the registry with reasons.
3. Validation failures: parser dictionary gained 失業対策事業費
   (nature) and 前年度繰上充用金 (purpose+nature) in parse_xlsx.py /
   parse_pdf.py / round2.py; the 12 affected source files are reparsed
   from cache. 伊賀市 2 records (1 thousand-yen source inconsistency)
   are left as-is, no tolerance added, no hand correction.
4. C-judgment 11 records (no alternative source) are untouched.
5. New schema keys are backfilled as null into all existing parsed
   records so the output schema stays uniform.

Downloads go through full_run.fetch (per-host gate: 1 concurrent
connection, >=1.1s between request starts, retries <=2).
Integration reuses full_run.finalize (pool dedupe by prefecture/area/
year, validation, index.json / exceptions regeneration).
By Melnus."""
import json, os, re, sys, hashlib, subprocess, datetime
from urllib.parse import urlparse, unquote

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr

RAW = fr.RAW
NEW_NATURE_KEYS = ('unemployment_measures_thousand_yen',
                   'prior_year_carryover_charge_thousand_yen')
NEW_PURPOSE_KEYS = ('prior_year_carryover_charge_thousand_yen',)
VALIDATION_REPARSE_TARGETS = [
    ('北海道', '厚真町', 2020), ('北海道', '厚真町', 2021),
    ('北海道', '厚真町', 2022), ('北海道', '厚真町', 2023),
    ('北海道', '厚真町', 2024), ('北海道', '士幌町', 2020),
    ('青森県', '階上町', 2020),
    ('高知県', '須崎市', 2020), ('高知県', '須崎市', 2021),
    ('高知県', '須崎市', 2022), ('高知県', '須崎市', 2023),
    ('高知県', '須崎市', 2024),
]

def magic_ok(path, url):
    try:
        with open(path, 'rb') as f:
            head = f.read(8)
    except OSError:
        return False
    low = url.lower().split('?')[0]
    if low.endswith(('.xlsx', '.xlsb', '.zip')):
        return head[:4] == b'PK\x03\x04'
    if low.endswith('.pdf'):
        return head[:4] == b'%PDF'
    if low.endswith('.xls'):
        return head[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
    return True

def local_path(url, pref):
    h = hashlib.md5(url.encode()).hexdigest()[:12]
    base = unquote(urlparse(url).path.rsplit('/', 1)[-1]) or 'file'
    base = re.sub(r'[^\w.\-]', '_', base)[:80]
    d = os.path.join(RAW, fr.SLUG.get(pref, 'misc'))
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f'{h}_{base}')

def fetch_target(state, url, pref):
    """Download (or reuse a valid cached copy) via the rate gate.
    Returns dinfo dict; registers into state['downloads']."""
    existing = state['downloads'].get(url, {})
    path = existing.get('path')
    if (existing.get('status') == 'ok' and path and os.path.exists(path)
            and os.path.getsize(path) > 0 and magic_ok(path, url)):
        return existing, 'cached'
    status, content, err = fr.fetch(url, binary=True)
    if content is None:
        dinfo = {'path': None, 'status': 'error', 'error': err, 'pref_hint': pref}
        state['downloads'][url] = dinfo
        return dinfo, 'download_failed'
    path = local_path(url, pref)
    with open(path, 'wb') as f:
        f.write(content)
    if not magic_ok(path, url):
        # e.g. WAF HTML stub saved under an .xlsx URL: not a data file.
        dinfo = {'path': path, 'status': 'error',
                 'error': f'content_magic_mismatch ({len(content)} bytes, head={content[:40]!r})',
                 'pref_hint': pref, 'size': len(content)}
        state['downloads'][url] = dinfo
        return dinfo, 'magic_mismatch'
    dinfo = {'path': path, 'status': 'ok', 'pref_hint': pref, 'size': len(content)}
    state['downloads'][url] = dinfo
    return dinfo, 'downloaded'

def parse_target(url, dinfo):
    """Parse one fetched file; .xlsb goes through LibreOffice conversion."""
    path = dinfo['path']
    if path.lower().endswith('.xlsb'):
        outdir = os.path.dirname(path)
        conv = os.path.splitext(path)[0] + '.xlsx'
        if not os.path.exists(conv):
            r = subprocess.run(
                ['soffice', '--headless', '--convert-to', 'xlsx',
                 '--outdir', outdir, path],
                capture_output=True, text=True, timeout=180)
            if not os.path.exists(conv):
                return {'error': f'xlsb conversion failed: {r.stderr.strip()[:200]}',
                        'pref_hint': dinfo.get('pref_hint')}
        from parse_xlsx import parse_excel
        try:
            rec = parse_excel(conv)
        except Exception as e:
            return {'error': repr(e)[:250], 'pref_hint': dinfo.get('pref_hint')}
        rec['_source_url'] = url
        rec['_source_name'] = os.path.basename(path)
        return {'records': [rec], 'pref_hint': dinfo.get('pref_hint')}
    _, pr = fr.parse_one((url, dinfo))
    return pr

def verify(records, pref, area, year):
    """Return (matched_record_or_None, description_of_what_was_found)."""
    found = []
    for r in records:
        if '_parse_error' in r:
            found.append(f"parse_error:{r['_parse_error'][:80]}")
            continue
        found.append(f"{r.get('prefecture')}/{r.get('area')}/FY{r.get('declared_fiscal_year')}")
        if (r.get('prefecture') == pref and r.get('area') == area
                and r.get('declared_fiscal_year') == year):
            return r, '; '.join(found)
    return None, '; '.join(found) or '(no records)'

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
    print(f'before: {before_total} records', flush=True)

    feas = json.load(open(os.path.join(BASE, 'round3_missing31.json')))
    targets = [r for r in feas['records'] if r['judgment'] in ('A', 'B')]
    results = []

    for t in targets:
        pref, area, year = t['prefecture'], t['municipality'], t['fiscal_year']
        judgment, subtype = t['judgment'], t.get('judgment_subtype')
        alt = t.get('alternative_source') or {}
        url = alt.get('file_url_if_verified')
        entry = {'judgment': judgment, 'subtype': subtype, 'prefecture': pref,
                 'municipality': area, 'fiscal_year': year, 'url': url}
        print(f"[{judgment}] {pref} {area} FY{year} ({subtype})", flush=True)

        if subtype == 'cache-reparse' and area == '八雲町':
            # Reparse the whole subprefecture zip from cache; the member
            # that failed before now parses via the externalReference repair.
            zip_url = None
            for u, d in state['downloads'].items():
                if 'cd7fd05033b3' in str(d.get('path')):
                    zip_url = u
                    break
            entry['url'] = zip_url
            if not zip_url:
                entry.update(outcome='failed', detail='cached zip not found in downloads state')
                results.append(entry); continue
            _, pr = fr.parse_one((zip_url, state['downloads'][zip_url]))
            rec, found = verify(pr.get('records', []), pref, area, year)
            if rec is None:
                entry.update(outcome='failed', detail=f'zip reparse did not yield target; found: {found}')
                results.append(entry); continue
            state['parsed'][zip_url] = pr
            entry.update(outcome='integrated', detail='cache zip reparse (externalReference repair)')
            results.append(entry); continue

        if not url:
            entry.update(outcome='failed', detail='no verified file URL in feasibility record')
            results.append(entry); continue

        dinfo, how = fetch_target(state, url, pref)
        entry['fetch'] = how
        if dinfo.get('status') != 'ok':
            # Keep the failure visible in the registry; do not integrate.
            state['parsed'][url] = {
                'error': f"round3 fetch failed: {dinfo.get('error')}",
                'pref_hint': pref}
            entry.update(outcome='failed', detail=f"fetch failed: {dinfo.get('error')}")
            results.append(entry)
            fr.save_state('downloads.json', state['downloads'])
            fr.save_state('parsed.json', state['parsed'])
            continue

        pr = parse_target(url, dinfo)
        if 'error' in pr:
            state['parsed'][url] = pr
            entry.update(outcome='failed', detail=f"parse failed: {pr['error']}")
            results.append(entry)
            fr.save_state('downloads.json', state['downloads'])
            fr.save_state('parsed.json', state['parsed'])
            continue

        rec, found = verify(pr.get('records', []), pref, area, year)
        if rec is None:
            # Year/municipality mismatch: never integrate, record reason.
            state['parsed'][url] = {
                'error': (f'round3 verification mismatch: expected {pref}/{area}/FY{year}, '
                          f'file declares {found}'),
                'pref_hint': pref}
            entry.update(outcome='failed',
                         detail=f'verification mismatch: expected {pref}/{area}/FY{year}, got {found}')
            results.append(entry)
            fr.save_state('downloads.json', state['downloads'])
            fr.save_state('parsed.json', state['parsed'])
            continue

        # Integrate only the verified record from this file (a combined
        # PDF could in principle carry other municipalities; those are
        # not part of this round's scope and would dedupe anyway, but
        # keep the pool change minimal and explicit).
        state['parsed'][url] = {'records': [rec], 'pref_hint': pref}
        v = fr.validate(rec, 'excel_template' if url.lower().endswith(('.xlsx', '.xlsb', '.xls'))
                        else 'pdf_text_layer')
        entry.update(outcome='integrated', detail=f'verified {pref}/{area}/FY{year}',
                     validation=v)
        results.append(entry)
        fr.save_state('downloads.json', state['downloads'])
        fr.save_state('parsed.json', state['parsed'])
        print(f'  -> integrated ({how}), validation={v}', flush=True)

    # ---- validation-failure reparse (dictionary additions) ----
    # Locate current source parent URLs from the data files.
    import glob
    parent_urls = {}
    for f in glob.glob(os.path.join(BASE, 'data', 'FY*-settlement_*.json')):
        for r in json.load(open(f)):
            if (r['prefecture'], r['area'], r['fiscal_year']) in VALIDATION_REPARSE_TARGETS:
                parent_urls[(r['prefecture'], r['area'], r['fiscal_year'])] = \
                    r['source_url'].split('#')[0]
    reparsed_parents = []
    for key in VALIDATION_REPARSE_TARGETS:
        parent = parent_urls.get(key)
        if not parent or parent in reparsed_parents:
            continue
        dinfo = state['downloads'].get(parent, {})
        if dinfo.get('status') != 'ok' or not os.path.exists(dinfo.get('path') or ''):
            print(f'validation reparse: cache missing for {parent}', flush=True)
            continue
        _, pr = fr.parse_one((parent, dinfo))
        if 'error' in pr:
            print(f'validation reparse FAILED {parent}: {pr["error"]}', flush=True)
            continue
        state['parsed'][parent] = pr
        reparsed_parents.append(parent)
        print(f'validation reparse ok: {parent[:100]}', flush=True)
    fr.save_state('parsed.json', state['parsed'])

    # ---- schema backfill: new keys as null where absent ----
    touched = 0
    for pr in state['parsed'].values():
        for r in pr.get('records', []):
            if '_parse_error' in r:
                continue
            nat = r.setdefault('expenditure_by_nature', {})
            pur = r.setdefault('expenditure_by_purpose', {})
            changed = False
            for k in NEW_NATURE_KEYS:
                if k not in nat:
                    nat[k] = None; changed = True
            for k in NEW_PURPOSE_KEYS:
                if k not in pur:
                    pur[k] = None; changed = True
            if changed:
                touched += 1
    print(f'schema backfill (new keys=null): {touched} parsed records touched', flush=True)
    fr.save_state('parsed.json', state['parsed'])

    # ---- finalize ----
    index, exceptions = fr.finalize(state)
    fr.write_exceptions_md(exceptions, index)
    after_total = sum(y['records_total'] for y in index['years'].values())
    all_ok = sum(p['all_checks_ok'] for y in index['years'].values()
                 for p in y['prefectures'].values())
    print(f'after: {after_total} records (+{after_total - before_total}); '
          f'all_checks_ok {all_ok}; exceptions {len(exceptions)}', flush=True)
    for y in sorted(index['years']):
        b = before['years'][y]['records_total']
        a = index['years'][y]['records_total']
        print(f'  FY{y}: {b} -> {a} (+{a - b})', flush=True)

    # ---- manifest append (past records immutable) ----
    from collections import Counter
    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    c_targets = [r for r in feas['records'] if r['judgment'] == 'C']
    manifest['full_run_round3'] = {
        'date': datetime.date.today().isoformat(),
        'scope': ('A-judgment 16 missing records (alternative xlsx x12, '
                  'original-link retry x2, cache reparse x2), B-judgment 4 '
                  'attempts (PDF route x2, .xlsb x1, WAF retry x1), '
                  'validation dictionary additions + cache reparse of the '
                  '12 affected source files. C-judgment 11 untouched.'),
        'rate_rule': 'per-host: 1 concurrent connection, >=1.1s between request starts, retries <=2',
        'schema_change': {
            'new_keys': {
                'expenditure_by_nature.unemployment_measures_thousand_yen': '失業対策事業費',
                'expenditure_by_nature.prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
                'expenditure_by_purpose.prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
            },
            'backfill': f'new keys backfilled as null into {touched} existing parsed records; '
                        'values only where the source file carries the row',
            'parser_changes': [
                'parse_xlsx.py / parse_pdf.py / round2.py: dictionary additions above',
                'parse_xlsx.py pick_sheet: allow 差替 suffix variant (普通会計の状況 差替)',
                'full_run.py finalize: .xlsb counted as excel_template; index/exceptions headers updated to round3',
            ],
        },
        'records_before': before_total,
        'records_after': after_total,
        'expected_total': 8705,
        'coverage_pct': round(after_total / 8705 * 100, 2),
        'all_checks_ok': all_ok,
        'target_results': results,
        'validation_reparse_parent_files': reparsed_parents,
        'validation_note': ('12 records （厚真町FY2020-2024, 士幌町FY2020, 階上町FY2020, '
                            '須崎市FY2020-2024) expected to pass after dictionary additions; '
                            '伊賀市FY2023/2024 1-thousand-yen source inconsistency left '
                            'as-is (no tolerance, no hand correction)'),
        'c_judgment_untouched': [
            {'prefecture': r['prefecture'], 'municipality': r['municipality'],
             'fiscal_year': r['fiscal_year']} for r in c_targets],
        'exceptions_remaining': len(exceptions),
        'exceptions_by_category': dict(Counter(e['category'] for e in exceptions)),
        'files': ['src/round3.py', 'round3_result.json',
                  'round3_feasibility.md', 'round3_missing31.md',
                  'round3_validation_format.md'],
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)

    json.dump({'before_total': before_total, 'after_total': after_total,
               'all_checks_ok': all_ok, 'results': results,
               'validation_reparse_parent_files': reparsed_parents,
               'schema_backfill_touched': touched,
               'exceptions_remaining': len(exceptions)},
              open(os.path.join(BASE, 'round3_result.json'), 'w'),
              ensure_ascii=False, indent=1)
    print('manifest full_run_round3 appended; round3_result.json written', flush=True)

if __name__ == '__main__':
    main()
