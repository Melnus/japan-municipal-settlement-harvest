# -*- coding: utf-8 -*-
"""Append the round-1 full-run record to manifest.json and print the
summary tables for the final report. Run after full_run.py finishes.
By Melnus."""
import json, os
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def main():
    index = json.load(open(os.path.join(BASE, 'index.json')))
    exceptions = json.load(open(os.path.join(BASE, 'exceptions.json')))
    pages = json.load(open(os.path.join(BASE, 'state', 'pages.json')))
    downloads = json.load(open(os.path.join(BASE, 'state', 'downloads.json')))
    parsed = json.load(open(os.path.join(BASE, 'state', 'parsed.json')))
    roster = json.load(open(os.path.join(BASE, 'state', 'roster.json')))

    per_year = {}
    for y, yi in index['years'].items():
        ok = sum(p['all_checks_ok'] for p in yi['prefectures'].values())
        per_year[y] = {'records': yi['records_total'], 'expected': yi['expected_total'],
                       'all_checks_ok': ok,
                       'pass_rate_pct': round(100.0 * ok / yi['records_total'], 2) if yi['records_total'] else 0}
    by_cat = Counter(e['category'] for e in exceptions)
    by_cat_pref = defaultdict(Counter)
    for e in exceptions:
        by_cat_pref[e['category']][e['prefecture']] += 1
    skipped_mixed = {pg.get('pref_hint'): pg.get('skipped_mixed_files', 0)
                     for pg in pages.values() if pg.get('skipped_mixed_files')}
    dl_errors = Counter(d.get('error') for d in downloads.values() if d.get('status') == 'error')
    roster_counts = {y: {p: len(v) for p, v in roster.get(y, {}).items()}
                     for y in ('2020', '2021', '2022', '2023', '2024')}

    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    manifest['full_run_round1'] = {
        'scope': '財政状況資料集 layer, all 47 prefectures, FY2020-FY2024, mechanical first pass; failures registered in exceptions.json for round 2, no manual per-municipality fixes',
        'method': 'MIC per-year index (r02-r06) -> prefecture pages (1-hop follow for index-type pages) -> download -> parse (unified template parsers) -> fiscal year assigned from the year declared inside each file -> validation (purpose sum / nature sum / revenue total / required fields / record count vs source_map)',
        'files_downloaded_ok': sum(1 for d in downloads.values() if d.get('status') == 'ok'),
        'files_download_failed': sum(1 for d in downloads.values() if d.get('status') == 'error'),
        'download_error_kinds': dict(dl_errors),
        'files_parsed_ok': sum(1 for p in parsed.values() if 'error' not in p),
        'files_parse_failed': sum(1 for p in parsed.values() if 'error' in p),
        'per_year': per_year,
        'exceptions_by_category': dict(by_cat),
        'mixed_page_files_skipped_by_keyword_filter': skipped_mixed,
        'roster_counts_from_mic_overview_zips': roster_counts,
        'roster_note': 'MIC overview ZIPs exclude designated cities by design; designated-city records come from MIC-hosted Excel files. Roster is used for municipality-code join and for naming missing municipalities.',
        'known_blockers_carried_over': [
            '岐阜県: attachment downloads redirect-loop (HTTP 301 self-reference) from this environment; registered as 取得不可 if it recurs in the run',
            '徳島県: all candidate files on the multi-year page were dropped by the mixed-page keyword filter (filenames/link texts carry no year or fiscal keywords); needs a per-prefecture rule in round 2',
            '鳥取県・岡山県: no file links found even after 1-hop follow; registered as インデックス下層未確定',
            '長野県: candidate list capped at 600 files after keyword filtering (archive page spans many years)',
        ],
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)

    print('== per year ==')
    for y in sorted(per_year):
        print(y, per_year[y])
    print('== exceptions by category ==')
    for cat, n in by_cat.most_common(): print(cat, n)
    print('== exceptions by category x prefecture (top) ==')
    for cat in by_cat:
        print(cat, dict(by_cat_pref[cat].most_common(8)))
    print('== per pref x year records (shortfalls only) ==')
    for y, yi in sorted(index['years'].items()):
        for pref, p in yi['prefectures'].items():
            if p['records'] != p['expected']:
                print(f"FY{y} {pref}: {p['records']}/{p['expected']}")

if __name__ == '__main__':
    main()
