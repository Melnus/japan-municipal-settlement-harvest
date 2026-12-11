# -*- coding: utf-8 -*-
"""M1 (Stage 4) annual-addition runner.

Runs the publication probe (src/autorun_probe.py); when a new fiscal
year is detected it drives the existing pipeline in annual-addition
mode and stops at a staged diff report:

  MIC route (Layer 1):
    card page for the new FY -> per-prefecture workbook download
    (sources_mic_card/, cached) -> sheet parse
    (round2.parse_kessan_card_sheet, the proven card parser) ->
    arithmetic validation (full_run.validate) -> staged records under
    staging/autorun/FY<year>/layer1/ -> diff vs the previous FY's layer1/
    records -> DIFF_REPORT.md + RUN_REPORT.md.

  e-Stat route (Layer 1.5):
    dataset-listing catalog for the new survey year ->
    layer15_work/catalog_autorun_<year>.json. The full fetch/parse of
    Layer 1.5 (~2.4 GB, multi-script) stays a supervised follow-on and
    is flagged as such in the run report.

Guardrails (by design):
  - layer1/ and manifest.json are NEVER written by this runner; staged
    output lives under staging/autorun/ until a human approves the
    merge.
  - Nothing is pushed to GitHub and nothing is published.
  - Numbers are never adjusted to force a total to match; validation
    failures are recorded as exceptions with both values kept.
  - Politeness: all downloads go through full_run.fetch / the e-Stat
    gate (>=1.1 s between request starts per host, 1 connection,
    <=2 retries).
  - robots.txt of each target host is honoured (autorun_probe's
    robots_check): URLs it disallows are skipped, recorded as
    exceptions, and every check is logged to
    state/autorun_robots_log.jsonl.

Usage:
  python3 src/autorun_runner.py              # probe + run if detected
  python3 src/autorun_runner.py --probe-only # probe only, print verdict
By Melnus.
"""
import hashlib, json, os, re, subprocess, sys, time
from urllib.parse import urljoin

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import openpyxl
import autorun_probe as ap
import full_run as fr
import mic_card_fetch as mcf
from parse_xlsx import grid_openpyxl
from round2 import parse_kessan_card_sheet

STAGING = os.path.join(BASE, 'staging', 'autorun')
CARD_DIR = os.path.join(BASE, 'sources_mic_card')
PREFS = list(fr.SLUG.keys())
CARD_PAGE = 'https://www.soumu.go.jp/iken/zaisei/card-{nn}.html'
DIFF_FIELDS = [
    'total_revenue_thousand_yen', 'total_expenditure_thousand_yen',
    'resident_population', 'census_population',
    'financial_capability_index', 'current_account_ratio',
    'real_debt_service_ratio', 'future_burden_ratio',
]


def run_probe():
    r = subprocess.run([sys.executable,
                        os.path.join(BASE, 'src', 'autorun_probe.py')],
                       capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    if r.returncode != 0:
        sys.stderr.write(r.stderr[-2000:])
        raise SystemExit(f'probe failed (exit {r.returncode})')
    state = json.load(open(os.path.join(BASE, 'state',
                                        'autorun_state.json')))
    return state


# ---------------- MIC annual-add ----------------

def card_plan(year):
    nn = year - 1999
    url = CARD_PAGE.format(nn=nn)
    if not ap.robots_allowed(url):
        raise RuntimeError(
            f'robots.txt disallows {url}; fetch skipped '
            f'(see state/autorun_robots_log.jsonl)')
    status, content, err = fr.fetch(url)
    if content is None:
        raise RuntimeError(f'{url}: {err}')
    html = fr.decode(content)
    p = fr.LinkParser(); p.feed(html)
    links = [(urljoin(url, h), t.strip()) for h, t in p.links]
    links = [(u, t) for u, t in links
             if re.search(r'\.(xlsx|xls|zip)$', u.split('?')[0], re.I)]
    plan = {}
    for pref in PREFS:
        plan[pref] = mcf.pref_files(year, pref, links)
    return url, plan


def download_books(year, plan):
    os.makedirs(CARD_DIR, exist_ok=True)
    books = []
    for pref in PREFS:
        for i, u in enumerate(plan[pref]):
            name = f'FY{year}_{fr.SLUG[pref]}_card{i+1}.xlsx'
            path = os.path.join(CARD_DIR, name)
            info = {'file': name, 'url': u, 'prefecture': pref,
                    'fiscal_year': year}
            if os.path.exists(path) and os.path.getsize(path) > 0:
                info['status'] = 'cached'
            elif not ap.robots_allowed(u):
                info['status'] = 'SKIPPED: robots.txt disallows'
                books.append(info)
                continue
            else:
                status, content, err = fr.fetch(u, binary=True)
                if content is None:
                    info['status'] = f'FAILED: {err}'
                    books.append(info)
                    continue
                with open(path, 'wb') as f:
                    f.write(content)
                info['status'] = 'downloaded'
            info['size'] = os.path.getsize(path)
            info['md5'] = hashlib.md5(open(path, 'rb').read()).hexdigest()
            books.append(info)
    return books


def validate_card(rec):
    v = fr.validate(rec, 'card')
    rt = rec.get('revenue_total_check_thousand_yen')
    tr = rec.get('total_revenue_thousand_yen')
    if rt is not None and tr is not None:
        v['revenue_total_ok'] = abs(rt - tr) < 0.5
    return v


def parse_books(year, books, page_url):
    per_pref = {p: [] for p in PREFS}
    exceptions = []
    fetched_at = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    for b in books:
        if b['status'].startswith('FAILED'):
            exceptions.append({'kind': 'download_failed', **b})
            continue
        if b['status'].startswith('SKIPPED'):
            exceptions.append({'kind': 'robots_disallowed', **b})
            continue
        path = os.path.join(CARD_DIR, b['file'])
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        for name in wb.sheetnames:
            m = re.match(r'^(\d+)', name)
            if not m:
                continue  # 目次 and other non-municipality sheets
            g = grid_openpyxl(wb[name])
            rec = parse_kessan_card_sheet(g, name)
            rec['prefecture'] = b['prefecture']
            rec['fiscal_year'] = year
            if len(m.group(1)) == 6:
                rec.setdefault('municipality_code', m.group(1))
            rec['source_route'] = 'mic_card_autorun'
            rec['source_url'] = b['url']
            rec['source_page'] = page_url
            rec['fetched_at'] = fetched_at
            v = validate_card(rec)
            rec['validation'] = v
            per_pref[b['prefecture']].append(rec)
            failed = [k for k, val in v.items() if val is False]
            if failed:
                exceptions.append({
                    'kind': 'validation_failed',
                    'prefecture': b['prefecture'], 'area': rec.get('area'),
                    'municipality_code': rec.get('municipality_code'),
                    'failed_checks': failed, 'validation': v,
                    'book': b['file']})
        wb.close()
    return per_pref, exceptions


def load_existing_year(year):
    idx = {}
    for pref in PREFS:
        path = os.path.join(BASE, 'data',
                            f'FY{year}-settlement_{fr.SLUG[pref]}.json')
        if not os.path.exists(path):
            continue
        for r in json.load(open(path)):
            key = (pref, r.get('municipality_code')) \
                if r.get('municipality_code') else (pref, r.get('area'))
            idx[key] = r
    return idx


def diff_vs_previous(year, per_pref):
    prev = load_existing_year(year - 1)
    matched, added, changed = 0, [], []
    field_changes = {}
    seen = set()
    for pref in PREFS:
        for rec in per_pref[pref]:
            key = (pref, rec.get('municipality_code')) \
                if rec.get('municipality_code') else (pref, rec.get('area'))
            old = prev.get(key) or prev.get((pref, rec.get('area')))
            if old is None:
                added.append({'prefecture': pref, 'area': rec.get('area'),
                              'municipality_code':
                                  rec.get('municipality_code')})
                continue
            matched += 1
            seen.add((pref, old.get('municipality_code'),
                      old.get('area')))
            diffs = []
            for f in DIFF_FIELDS:
                if old.get(f) != rec.get(f):
                    diffs.append({'field': f, 'previous': old.get(f),
                                  'new': rec.get(f)})
                    field_changes[f] = field_changes.get(f, 0) + 1
            if diffs:
                changed.append({'prefecture': pref,
                                'area': rec.get('area'),
                                'municipality_code':
                                    rec.get('municipality_code'),
                                'diffs': diffs})
    removed = [{'prefecture': p, 'area': r.get('area'),
                'municipality_code': r.get('municipality_code')}
               for (p, code), r in prev.items()
               if (p, code, r.get('area')) not in seen
               and not any(c[0] == p and c[2] == r.get('area')
                           for c in seen)]
    return {'previous_year': year - 1, 'matched': matched,
            'changed_records': changed, 'added': added,
            'removed_candidates': removed,
            'field_change_counts': field_changes}


def run_mic_year(year, outdir):
    page_url, plan = card_plan(year)
    books = download_books(year, plan)
    per_pref, exceptions = parse_books(year, books, page_url)
    data_dir = os.path.join(outdir, 'data')
    os.makedirs(data_dir, exist_ok=True)
    total, passed = 0, 0
    for pref in PREFS:
        recs = per_pref[pref]
        if not recs:
            continue
        total += len(recs)
        passed += sum(1 for r in recs
                      if all(v is not False
                             for v in r['validation'].values()))
        path = os.path.join(data_dir,
                            f'FY{year}-settlement_{fr.SLUG[pref]}.json')
        json.dump(recs, open(path, 'w'), ensure_ascii=False, indent=1)
    json.dump(exceptions, open(os.path.join(outdir, 'exceptions.json'),
                               'w'), ensure_ascii=False, indent=1)
    diff = diff_vs_previous(year, per_pref)
    json.dump(diff, open(os.path.join(outdir, 'diff.json'), 'w'),
              ensure_ascii=False, indent=1)
    lines = [f'# FY{year} 差分レポート（前年度 FY{year-1} との比較）', '',
             f'- 照合できた団体: {diff["matched"]}',
             f'- 主要項目に変化のあった団体: {len(diff["changed_records"])}',
             f'- 新規（前年度に無い）: {len(diff["added"])}',
             f'- 消失候補（要確認）: {len(diff["removed_candidates"])}',
             '', '## 項目別の変化件数', '']
    for f, c in sorted(diff['field_change_counts'].items(),
                       key=lambda kv: -kv[1]):
        lines.append(f'- {f}: {c}件')
    lines += ['', '詳細は diff.json を参照。数値は補正していない。']
    open(os.path.join(outdir, 'DIFF_REPORT.md'), 'w').write(
        '\n'.join(lines) + '\n')
    return {'fiscal_year': year, 'books': len(books),
            'books_failed': sum(1 for b in books
                                if b['status'].startswith('FAILED')),
            'records': total, 'validation_passed': passed,
            'exceptions': len(exceptions),
            'diff_matched': diff['matched'],
            'diff_changed': len(diff['changed_records']),
            'diff_added': len(diff['added']),
            'diff_removed_candidates': len(diff['removed_candidates'])}


# ---------------- e-Stat catalog ----------------

ESTAT_LIST = (
    'https://www.e-stat.go.jp/stat-search/files?layout=dataset&cycle=7'
    '&year={year}0&month=0&toukei=00200251&tstat=000001077755'
    '&tclass1=000001077756&tclass2=000001077757&tclass3val=0&page={page}'
)
ESTAT_UA = {'User-Agent':
            'Mozilla/5.0 (municipal-settlement-harvest; '
            '+https://github.com/Melnus/japan-municipal-settlement-harvest)'}


def run_estat_catalog(survey_year):
    import requests
    import autorun_probe as ap
    # layer15_catalog.py cannot be imported in this environment (it
    # imports beautifulsoup4 at module level, which is not installed),
    # so the listing URL/UA are mirrored here and fetching/parsing go
    # through autorun_probe's stdlib equivalents (same politeness gate,
    # same record shape as layer15_catalog.parse_page).
    session = requests.Session()
    session.headers.update(ESTAT_UA)
    if not ap.robots_allowed(ESTAT_LIST.format(year=survey_year, page=1)):
        return {'survey_year': survey_year, 'datasets': 0,
                'robots_disallowed': True,
                'note': 'e-Stat robots.txt disallows the listing URL; '
                        'catalog not taken (see '
                        'state/autorun_robots_log.jsonl).'}
    items = []
    for page in range(1, 21):
        url = ESTAT_LIST.format(year=survey_year, page=page)
        r = ap._estat_get(session, url)
        if r is None:
            break
        got = ap.estat_parse_listing(r.text)
        if not got:
            break
        items.extend(got)
    out = os.path.join(BASE, 'layer15_work',
                       f'catalog_autorun_{survey_year}.json')
    json.dump({'survey_year': survey_year, 'datasets': items,
               'catalogued_at': time.strftime('%Y-%m-%dT%H:%M:%S%z')},
              open(out, 'w'), ensure_ascii=False, indent=1)
    return {'survey_year': survey_year, 'datasets': len(items),
            'catalog_file': os.path.relpath(out, BASE)}


# ---------------- main ----------------

def main():
    probe_only = '--probe-only' in sys.argv
    state = run_probe()
    mic = state.get('mic_card', {})
    est = state.get('estat', {})
    if probe_only or not state.get('change_detected'):
        print('RUNNER: no new publication detected; nothing to run.'
              if not probe_only else 'RUNNER: probe-only mode.')
        return 0
    stamp = time.strftime('%Y%m%d')
    summaries = []
    if mic.get('published'):
        year = mic['candidate_fiscal_year']
        outdir = os.path.join(STAGING, f'FY{year}')
        os.makedirs(outdir, exist_ok=True)
        s = run_mic_year(year, outdir)
        summaries.append(('mic', s))
    if est.get('published'):
        s = run_estat_catalog(est['candidate_survey_year'])
        s['note'] = ('Layer 1.5 full fetch/parse is a supervised '
                     'follow-on; only the catalog was taken.')
        summaries.append(('estat', s))
    report = ['# 自走ランナー実行レポート', '',
              f"実行日時: {time.strftime('%Y-%m-%d %H:%M %Z')}", '']
    for kind, s in summaries:
        report.append(f'## {kind}')
        report.append('```json')
        report.append(json.dumps(s, ensure_ascii=False, indent=1))
        report.append('```')
        report.append('')
    report.append('次の手順（人の承認が必要）：ステージング内容を確認し、'
                  '問題なければ layer1/ への統合と manifest 更新、'
                  'リポジトリへの差分 push を別途実施する。'
                  'このランナーは公開を自動で行わない。')
    outdir = os.path.join(STAGING,
                          f"FY{mic['candidate_fiscal_year']}"
                          if mic.get('published') else 'estat')
    os.makedirs(outdir, exist_ok=True)
    open(os.path.join(outdir, 'RUN_REPORT.md'), 'w').write(
        '\n'.join(report) + '\n')
    print('RUNNER_RESULT ' + json.dumps(
        {'summaries': [s for _, s in summaries],
         'report': os.path.relpath(
             os.path.join(outdir, 'RUN_REPORT.md'), BASE)},
        ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
