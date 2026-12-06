# -*- coding: utf-8 -*-
"""Round-2 exception handling for the nationwide settlement harvest.

Scope (user instruction: 自走して):
1. Link-confirmed prefectures from link_map.json: Tokyo 310, Aichi 212
   (FY2020-2023), Tokushima 120, Fukushima 118 (FY2020-2021).
2. Candidates: Hokkaido subprefecture ZIPs (14 x 5 years; the 全道事務組合
   xlsx is excluded as it is not a municipality), Yamanashi kessan-card
   workbooks (1 book per year, 27 municipality sheets; format differs from
   the unified 資料集 template, so records carry an explicit format note).
3. Residual exceptions are handled separately (retry of failed page crawls
   via full_run stages); nothing is hand-corrected into a "confirmed" value.

Downloads go through full_run.fetch (per-host gate: 1 concurrent connection,
>=1.1s between request starts, retries <=2). Extension-less URLs (Tokyo)
are saved with an extension sniffed from the file magic.
Integration reuses full_run.finalize: pool dedupe by (prefecture, area,
year), validation, index.json / exceptions regeneration.
By Melnus."""
import json, os, re, sys, hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse, unquote

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr
from parse_xlsx import norm, find_labels, value_right, text_right, grid_openpyxl

RAW = fr.RAW

def sniff_ext(content):
    if content[:4] == b'PK\x03\x04':
        return '.xlsx'  # xlsx and zip share magic; caller overrides for known zips
    if content[:4] == b'%PDF':
        return '.pdf'
    if content[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        return '.xls'
    return '.bin'

def download_round2(item):
    url, pref = item['url'], item['pref']
    # deterministic local path (same scheme as full_run.local_path_for, but
    # extension is decided after sniffing for extension-less URLs)
    h = hashlib.md5(url.encode()).hexdigest()[:12]
    base = unquote(urlparse(url).path.rsplit('/', 1)[-1]) or 'file'
    base = re.sub(r'[^\w.\-]', '_', base)[:80]
    d = os.path.join(RAW, fr.SLUG.get(pref, 'misc'))
    os.makedirs(d, exist_ok=True)
    known_ext = os.path.splitext(base)[1].lower()
    if known_ext in ('.xlsx', '.xls', '.pdf', '.zip'):
        path = os.path.join(d, f'{h}_{base}')
        if os.path.exists(path) and os.path.getsize(path) > 0:
            return url, {'path': path, 'status': 'ok', 'pref_hint': pref, 'cached': True}
    else:
        for ext in ('.xlsx', '.pdf', '.xls'):
            cand = os.path.join(d, f'{h}_{base}{ext}')
            if os.path.exists(cand) and os.path.getsize(cand) > 0:
                return url, {'path': cand, 'status': 'ok', 'pref_hint': pref, 'cached': True}
    status, content, err = fr.fetch(url, binary=True)
    if content is None:
        return url, {'path': None, 'status': 'error', 'error': err, 'pref_hint': pref}
    if known_ext in ('.xlsx', '.xls', '.pdf', '.zip'):
        path = os.path.join(d, f'{h}_{base}')
    else:
        path = os.path.join(d, f'{h}_{base}{sniff_ext(content)}')
    with open(path, 'wb') as f:
        f.write(content)
    return url, {'path': path, 'status': 'ok', 'pref_hint': pref, 'size': len(content)}

# ---------------- Yamanashi kessan-card sheet parser ----------------

NATURE_LABELS = {
    'personnel_thousand_yen': '人件費', 'assistance_thousand_yen': '扶助費',
    'public_debt_thousand_yen': '公債費', 'goods_services_thousand_yen': '物件費',
    'maintenance_thousand_yen': '維持補修費', 'subsidies_etc_thousand_yen': '補助費等',
    'transfers_out_thousand_yen': '繰出金', 'reserve_funds_thousand_yen': '積立金',
    'investments_loans_thousand_yen': '投資・出資金・貸付金',
    'ordinary_construction_thousand_yen': '普通建設事業費',
    'disaster_recovery_thousand_yen': '災害復旧事業費',
    # Round-3: same dictionary additions as parse_xlsx.py (new schema keys).
    'unemployment_measures_thousand_yen': '失業対策事業費',
    'prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
}
PURPOSE_LABELS = {
    'assembly_thousand_yen': '議会費', 'general_affairs_thousand_yen': '総務費',
    'welfare_thousand_yen': '民生費', 'hygiene_thousand_yen': '衛生費',
    'labour_thousand_yen': '労働費', 'agriculture_forestry_fisheries_thousand_yen': '農林水産業費',
    'commerce_industry_thousand_yen': '商工費', 'civil_engineering_thousand_yen': '土木費',
    'fire_service_thousand_yen': '消防費', 'education_thousand_yen': '教育費',
    'disaster_recovery_thousand_yen': '災害復旧費', 'public_debt_thousand_yen': '公債費',
    'miscellaneous_thousand_yen': '諸支出金',
    # Round-3: same dictionary addition as parse_xlsx.py.
    'prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
}
FW = str.maketrans('０１２３４５６７８９', '0123456789')

def parse_kessan_card_sheet(g, sheet_name):
    """One municipality sheet of the Yamanashi 決算カード workbook.
    Label-driven with column bands: nature labels sit at col<=10 with values
    at col 13; purpose labels at col 49 with values at col 58; summary block
    labels at col 78/84/86 with values at col 93/97. Values that the card
    does not carry stay null."""
    rec = {'prefecture': '山梨県'}
    m = re.match(r'\d+(.+)$', sheet_name)
    rec['area'] = m.group(1) if m else sheet_name
    year = None
    for (r, c), v in sorted(g.items()):
        if isinstance(v, str) and r <= 3:
            mm = re.search(r'令和\s*(\d+)\s*年度', v.translate(FW))
            if mm:
                year = 2018 + int(mm.group(1)); break
    rec['declared_fiscal_year'] = year
    def band(label, col_lo, col_hi):
        for (r, c) in find_labels(g, label):
            if col_lo <= c <= col_hi:
                return value_right(g, r, c)
        return None
    rec['total_revenue_thousand_yen'] = band('歳入総額', 70, 90)
    rec['total_expenditure_thousand_yen'] = band('歳出総額', 70, 90)
    rec['real_balance_thousand_yen'] = band('実質収支', 70, 90)
    rec['standard_fiscal_scale_thousand_yen'] = band('標準財政規模', 80, 95)
    rec['financial_capability_index'] = band('財政力指数', 80, 95)
    rec['real_debt_service_ratio'] = band('実質公債費比率', 80, 100)
    rec['future_burden_ratio'] = band('将来負担比率', 80, 100)
    # 経常収支比率 label sits one row above its value on the card
    car = None
    for (r, c) in find_labels(g, '経常収支比率'):
        if 30 <= c <= 45:
            for rr in (r, r + 1, r + 2):
                for cc in range(c + 1, c + 12):
                    v = g.get((rr, cc))
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        car = v; break
                if car is not None: break
        if car is not None: break
    rec['current_account_ratio'] = car
    # census: 令和２年国調 (full-width digits in the label); the same label
    # also appears in the 産業構造 header with no population value, so only
    # accept a numeric hit.
    census = None
    for (r, c), v in sorted(g.items()):
        if isinstance(v, str) and '国調' in v and r <= 4:
            mm = re.search(r'令和\s*(\d+)\s*年国調', v.translate(FW))
            if mm and int(mm.group(1)) == 2:
                val = value_right(g, r, c)
                if isinstance(val, (int, float)):
                    census = val
    rec['census_population'] = census
    # resident population: 令 X. 1. 1 rows, take the latest year
    resident, best = None, -1
    for (r, c), v in g.items():
        if isinstance(v, str):
            mm = re.search(r'令\s*(\d+)\.\s*1\.\s*1', v.translate(FW))
            if mm and int(mm.group(1)) > best:
                val = value_right(g, r, c)
                if isinstance(val, (int, float)):
                    best = int(mm.group(1)); resident = val
    rec['resident_population'] = resident
    rec['resident_population_reiwa_year'] = (best + 2018) if best > 0 else None
    rec['total_area_km2'] = band('面積', 15, 30)
    rec['households'] = None  # not carried on the kessan card sheet
    rec['expenditure_by_nature'] = {k: band(lab, 1, 10) for k, lab in NATURE_LABELS.items()}
    rec['expenditure_by_purpose'] = {k: band(lab, 45, 55) for k, lab in PURPOSE_LABELS.items()}
    rec['revenue_total_check_thousand_yen'] = band('歳入合計', 1, 10)
    rec['source_format'] = '決算カード（市町村決算状況）'
    rec['format_note'] = '財政状況資料集統一様式ではなく決算カード様式（山梨県：1ブック全市町村シート別収録）。資料集にあって決算カードに無い項目はnull。'
    return rec

def parse_yamanashi_book(path, url):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    recs = []
    for name in wb.sheetnames:
        if name == '目次':
            continue
        g = grid_openpyxl(wb[name])
        r = parse_kessan_card_sheet(g, name)
        r['_source_url'] = url + '#' + name
        r['_source_name'] = os.path.basename(path)
        recs.append(r)
    wb.close()
    return recs

# ---------------- item collection ----------------

def collect_items():
    lm = json.load(open(os.path.join(BASE, 'link_map.json')))
    items = []  # {url, pref, group}
    plan = {
        '東京都': ['2020', '2021', '2022', '2023', '2024'],
        '愛知県': ['2020', '2021', '2022', '2023'],
        '徳島県': ['2020', '2021', '2022', '2023', '2024'],
        '福島県': ['2020', '2021'],
    }
    for pref, years in plan.items():
        for y in years:
            for link in lm['prefectures'][pref][y]['links']:
                items.append({'url': link['url'], 'pref': pref, 'group': f'{pref} FY{y}'})
    # Hokkaido: subprefecture zips only; exclude the 全道事務組合 xlsx
    excluded = []
    for y in ['2020', '2021', '2022', '2023', '2024']:
        for link in lm['prefectures']['北海道'][y]['links']:
            if link.get('kind') == '振興局別zip':
                items.append({'url': link['url'], 'pref': '北海道', 'group': f'北海道 FY{y}'})
            else:
                excluded.append({'prefecture': '北海道', 'fiscal_year': int(y),
                                 'url': link['url'], 'text': link.get('text'),
                                 'reason': '全道事務組合分であり市町村レコードではないため対象外'})
    # dedupe by url
    seen, uniq = set(), []
    for it in items:
        if it['url'] not in seen:
            seen.add(it['url']); uniq.append(it)
    return uniq, excluded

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

    items, excluded = collect_items()
    print(f'round2 download items: {len(items)} (excluded non-municipality: {len(excluded)})', flush=True)
    json.dump(excluded, open(os.path.join(BASE, 'state', 'round2_excluded.json'), 'w'),
              ensure_ascii=False, indent=1)

    todo = [it for it in items
            if not (state['downloads'].get(it['url'], {}).get('status') == 'ok'
                    and os.path.exists(state['downloads'][it['url']].get('path') or ''))]
    print(f'to download (not cached ok): {len(todo)}', flush=True)
    done = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(download_round2, it): it for it in todo}
        for fut in as_completed(futs):
            url, dinfo = fut.result()
            state['downloads'][url] = dinfo
            done += 1
            if done % 25 == 0:
                print(f'  downloaded {done}/{len(todo)}', flush=True)
                fr.save_state('downloads.json', state['downloads'])
    fr.save_state('downloads.json', state['downloads'])
    ok = sum(1 for it in items if state['downloads'].get(it['url'], {}).get('status') == 'ok')
    print(f'downloads ok: {ok}/{len(items)}', flush=True)

    # parse (re-parse round2 items even if a stale parse entry exists, e.g.
    # a previous failure under the same URL)
    parse_todo = [(it['url'], state['downloads'][it['url']]) for it in items
                  if state['downloads'].get(it['url'], {}).get('status') == 'ok']
    done = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fr.parse_one, it): it for it in parse_todo}
        for fut in as_completed(futs):
            url, pr = fut.result()
            state['parsed'][url] = pr
            done += 1
            if done % 50 == 0:
                print(f'  parsed {done}/{len(parse_todo)}', flush=True)
                fr.save_state('parsed.json', state['parsed'])
    fr.save_state('parsed.json', state['parsed'])

    # Yamanashi from cache
    lm = json.load(open(os.path.join(BASE, 'link_map.json')))
    for y in ['2020', '2021', '2022', '2023', '2024']:
        link = lm['prefectures']['山梨県'][y]['links'][0]
        url = link['url']
        dinfo = state['downloads'].get(url, {})
        path = dinfo.get('path')
        if not path or not os.path.exists(path):
            print(f'Yamanashi FY{y}: cache missing for {url}', flush=True)
            continue
        recs = parse_yamanashi_book(path, url)
        state['parsed'][url] = {'records': recs, 'pref_hint': '山梨県'}
        print(f'Yamanashi FY{y}: {len(recs)} sheet records', flush=True)
    fr.save_state('parsed.json', state['parsed'])

    index, exceptions = fr.finalize(state)
    fr.write_exceptions_md(exceptions, index)
    after_total = sum(y['records_total'] for y in index['years'].values())
    print(f'after: {after_total} records (+{after_total - before_total}); exceptions {len(exceptions)}', flush=True)
    for y in sorted(index['years']):
        b = before['years'][y]['records_total']
        a = index['years'][y]['records_total']
        print(f'  FY{y}: {b} -> {a} (+{a - b})', flush=True)

if __name__ == '__main__':
    main()
