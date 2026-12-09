# -*- coding: utf-8 -*-
"""Phase B: full MIC settlement-card cross-check sweep.

Downloads every per-prefecture 市町村決算カード workbook for
FY2020-FY2024 (MIC pages card-21..card-25) through full_run.fetch
(per-host gate: 1 concurrent, >=1.1s between request starts, <=2
retries), parses every municipality sheet with the proven
round2.parse_kessan_card_sheet, and compares each card record against
the existing layer-1 record in layer1/ (READ-ONLY: layer1/ is never
written). Differences are recorded with BOTH values in a deviation
candidate ledger; nothing is corrected.

Comparison classification (stated here and in the ledger):
- Amounts / populations (thousand-yen and head counts, published as
  integers): any numeric difference is a real deviation.
- Ratios published to 1 decimal (current_account_ratio,
  real_debt_service_ratio, future_burden_ratio) and total_area_km2
  (1 decimal): |diff| <= 0.05 (half of the last published digit) is
  classified 'rounding_only'; larger is a real deviation.
- financial_capability_index (2 decimals): |diff| <= 0.005 rounding.
- One side null (card shows '-' / not carried, or record is null)
  while the other side has a value: real deviation, kind
  'value_vs_blank'.
- households is not carried on the card and is NOT compared.
By Melnus."""
import json, os, re, sys, hashlib, datetime
from urllib.parse import urljoin

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import openpyxl
import full_run as fr
from parse_xlsx import grid_openpyxl
from round2 import parse_kessan_card_sheet
from mic_card import CMP_KEYS, find_sheet  # noqa: F401  (find_sheet kept for parity)
import mic_card_fetch as mcf

PAGES = {
    2020: 'https://www.soumu.go.jp/iken/zaisei/card-21.html',
    2021: 'https://www.soumu.go.jp/iken/zaisei/card-22.html',
    2022: 'https://www.soumu.go.jp/iken/zaisei/card-23.html',
    2023: 'https://www.soumu.go.jp/iken/zaisei/card-24.html',
    2024: 'https://www.soumu.go.jp/iken/zaisei/card-25.html',
}
CARD_DIR = os.path.join(BASE, 'sources_mic_card')
PREFS = list(fr.SLUG.keys())  # 47 prefectures, canonical order

RATIO1 = {'current_account_ratio', 'real_debt_service_ratio',
          'future_burden_ratio', 'total_area_km2'}
TOL = {'financial_capability_index': 0.005}


def classify(field, card_v, rec_v):
    """None if equal/rounding-only handled by caller; returns
    (kind, is_real) or None when values are considered equal."""
    if card_v == rec_v:
        return None
    if isinstance(card_v, (int, float)) and isinstance(rec_v, (int, float)) \
            and not isinstance(card_v, bool) and not isinstance(rec_v, bool):
        tol = TOL.get(field, 0.05 if field in RATIO1 else 0.0)
        if abs(card_v - rec_v) <= tol:
            return ('rounding_only', False)
        return ('value_mismatch', True)
    # one side null / non-numeric
    if card_v is None or rec_v is None:
        return ('value_vs_blank', True)
    return ('value_mismatch', True)


def compare_records(card, exist):
    """-> (real_diffs, rounding_diffs); each diff is a dict."""
    real, rounding = [], []
    for k in CMP_KEYS:
        c = classify(k, card.get(k), exist.get(k))
        if c:
            d = {'field': k, 'card_value': card.get(k),
                 'record_value': exist.get(k), 'kind': c[0]}
            (real if c[1] else rounding).append(d)
    for sec in ('expenditure_by_nature', 'expenditure_by_purpose'):
        cd, ed = card.get(sec) or {}, exist.get(sec) or {}
        for k in sorted(set(cd) | set(ed)):
            c = classify(f'{sec}.{k}', cd.get(k), ed.get(k))
            if c:
                d = {'field': f'{sec}.{k}', 'card_value': cd.get(k),
                     'record_value': ed.get(k), 'kind': c[0]}
                (real if c[1] else rounding).append(d)
    return real, rounding


# ---------------- phase 1: plan ----------------

def build_plan():
    plan = {}   # "year:pref" -> [urls]
    page_status = {}
    for year, url in PAGES.items():
        status, content, err = fr.fetch(url)
        if content is None:
            page_status[year] = f'FAILED: {err}'
            print(f'page FY{year} {url}: FAILED {err}', flush=True)
            continue
        html = fr.decode(content)
        p = fr.LinkParser(); p.feed(html)
        links = [(urljoin(url, h), t.strip()) for h, t in p.links]
        links = [(u, t) for u, t in links
                 if re.search(r'\.(xlsx|xls|zip|pdf)$', u.split('?')[0], re.I)]
        page_status[year] = f'ok ({len(links)} file links)'
        for pref in PREFS:
            urls = mcf.pref_files(year, pref, links)
            plan[f'{year}:{pref}'] = urls
            print(f'FY{year} {pref}: {len(urls)} book(s)', flush=True)
    json.dump({'pages': {str(y): PAGES[y] for y in PAGES},
               'page_status': page_status, 'plan': plan},
              open(os.path.join(BASE, 'card_sweep_plan.json'), 'w'),
              ensure_ascii=False, indent=1)
    return plan


# ---------------- phase 2: download ----------------

def download_all(plan):
    books = []  # dicts: file,url,page,pref,year,status,size,md5
    for key, urls in plan.items():
        year, pref = key.split(':')
        year = int(year)
        for i, u in enumerate(urls):
            name = f'FY{year}_{fr.SLUG[pref]}_card{i+1}.xlsx'
            path = os.path.join(CARD_DIR, name)
            info = {'file': name, 'url': u, 'page': PAGES[year],
                    'prefecture': pref, 'fiscal_year': year}
            if os.path.exists(path) and os.path.getsize(path) > 0:
                info['status'] = 'cached'
            else:
                status, content, err = fr.fetch(u, binary=True)
                if content is None:
                    info['status'] = f'FAILED: {err}'
                    print(f'  FAILED {name}: {err}', flush=True)
                    books.append(info)
                    continue
                with open(path, 'wb') as f:
                    f.write(content)
                info['status'] = 'downloaded'
                print(f'  saved {name} ({len(content)} bytes)', flush=True)
            info['size'] = os.path.getsize(path)
            info['md5'] = hashlib.md5(open(path, 'rb').read()).hexdigest()
            info['stored'] = f'sources_mic_card/{name}'
            books.append(info)
    json.dump(books, open(os.path.join(BASE, 'card_sweep_books.json'), 'w'),
              ensure_ascii=False, indent=1)
    return books


# ---------------- phase 3: compare ----------------

def load_existing():
    idx = {}
    total = 0
    for year in PAGES:
        for pref in PREFS:
            path = os.path.join(BASE, 'data',
                                f'FY{year}-settlement_{fr.SLUG[pref]}.json')
            for r in json.load(open(path)):
                idx[(pref, year, r['area'])] = r
                total += 1
    return idx, total


def compare_all(books):
    existing, total_records = load_existing()
    matched_keys = set()
    deviations = []       # records with >=1 real diff
    rounding_only = []    # records whose only diffs are rounding
    unmatched_sheets = [] # card sheets with no existing record
    year_mismatch = []
    per_field = {}
    books_done = 0
    sheets_parsed = 0
    for b in books:
        if b['status'].startswith('FAILED'):
            continue
        path = os.path.join(CARD_DIR, b['file'])
        pref, year = b['prefecture'], b['fiscal_year']
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        for name in wb.sheetnames:
            if not re.match(r'^\d+', name):
                continue  # 目次 and any non-municipality sheet
            g = grid_openpyxl(wb[name])
            card = parse_kessan_card_sheet(g, name)
            card['prefecture'] = pref
            sheets_parsed += 1
            area = card['area']
            if card.get('declared_fiscal_year') not in (None, year):
                year_mismatch.append({'prefecture': pref, 'area': area,
                                      'book': b['file'], 'sheet': name,
                                      'book_year': year,
                                      'declared_year': card['declared_fiscal_year']})
            exist = existing.get((pref, year, area))
            if exist is None:
                unmatched_sheets.append({'prefecture': pref, 'fiscal_year': year,
                                         'area': area, 'book': b['file'],
                                         'sheet': name})
                continue
            matched_keys.add((pref, year, area))
            real, rounding = compare_records(card, exist)
            for d in real + rounding:
                per_field[d['field']] = per_field.get(d['field'], 0) + 1
            entry = {'prefecture': pref, 'fiscal_year': year, 'area': area,
                     'municipality_code': exist.get('municipality_code'),
                     'book': b['file'], 'sheet': name,
                     'book_url': b['url']}
            if real:
                deviations.append({**entry, 'diffs': real,
                                   'rounding_diffs': rounding})
            elif rounding:
                rounding_only.append({**entry, 'rounding_diffs': rounding})
        wb.close()
        books_done += 1
        print(f'compared {b["file"]} (books done {books_done})', flush=True)
    unmatched_records = [
        {'prefecture': p, 'fiscal_year': y, 'area': a,
         'municipality_code': r.get('municipality_code')}
        for (p, y, a), r in existing.items() if (p, y, a) not in matched_keys]
    return {
        'total_records': total_records,
        'matched_records': len(matched_keys),
        'deviations': deviations,
        'rounding_only': rounding_only,
        'unmatched_sheets': unmatched_sheets,
        'unmatched_records': unmatched_records,
        'year_mismatch': year_mismatch,
        'per_field_diff_records': per_field,
        'books_compared': books_done,
        'sheets_parsed': sheets_parsed,
    }


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    plan = None
    if mode in ('plan', 'all'):
        raw = build_plan()
        plan = raw
    books = None
    if mode in ('download', 'all'):
        if plan is None:
            plan = json.load(open(os.path.join(BASE, 'card_sweep_plan.json')))['plan']
        books = download_all(plan)
    if mode in ('compare', 'all'):
        if books is None:
            books = json.load(open(os.path.join(BASE, 'card_sweep_books.json')))
        res = compare_all(books)
        n_match = res['matched_records']
        n_dev = len(res['deviations'])
        summary = {
            'date': datetime.date.today().isoformat(),
            'route': '総務省 市町村決算カード 県別ブック (card-21..card-25) を照合層として使用。既存 layer1/ は読み取りのみ、一切上書きしていない。',
            'classification_rule': (
                '金額・人口（千円・人、整数公表）は差があれば実差異。'
                '小数1位公表の比率・面積は |差|<=0.05 を丸め差 (rounding_only) とし実差異に数えない。'
                '財政力指数（小数2位）は |差|<=0.005 を丸め差。'
                '片側 null（カード「−」等）と数値の食い違いは実差異 (value_vs_blank)。'
                '世帯数は決算カードに無いため照合対象外。'),
            'books_total': len(books),
            'books_failed': [b['file'] for b in books if b['status'].startswith('FAILED')],
            'books_compared': res['books_compared'],
            'sheets_parsed': res['sheets_parsed'],
            'existing_records_total': res['total_records'],
            'matched_records': n_match,
            'coverage_pct': round(n_match / res['total_records'] * 100, 2) if res['total_records'] else None,
            'exact_match_records': n_match - n_dev - len(res['rounding_only']),
            'rounding_only_records': len(res['rounding_only']),
            'deviation_records': n_dev,
            'exact_match_pct_of_matched': round((n_match - n_dev - len(res['rounding_only'])) / n_match * 100, 2) if n_match else None,
            'per_field_diff_records': res['per_field_diff_records'],
            'unmatched_card_sheets': res['unmatched_sheets'],
            'unmatched_existing_records': res['unmatched_records'],
            'declared_year_mismatches': res['year_mismatch'],
        }
        out = {'summary': summary, 'deviations': res['deviations'],
               'rounding_only_records': res['rounding_only']}
        json.dump(out, open(os.path.join(BASE, 'deviation_candidates.json'), 'w'),
                  ensure_ascii=False, indent=1)
        print(json.dumps(summary, ensure_ascii=False, indent=1), flush=True)
        print('deviation_candidates.json written', flush=True)


if __name__ == '__main__':
    main()
