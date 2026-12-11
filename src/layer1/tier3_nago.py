# -*- coding: utf-8 -*-
"""Tier-3 route integration: Nago City FY2023, from the city's own
published settlement card (決算カード).

Background: the Okinawa Prefecture route file for Nago FY2023 is a
partial file (only the last three sheets), so no record existed, and
the earlier individual check concluded the city site carried only
newsletter overviews. That was a miss: the city publishes per-year
settlement cards (決算カード) as PDFs, and the FY2023 card carries
the full ordinary-account tables (revenue / purpose / nature, in
thousand yen) plus the summary indicators.

Method notes:
- Extraction is label-driven over pdftotext -bbox word coordinates
  (the card is a single landscape page; left half = revenue/nature,
  right half = purpose/indicators).
- Cross-check (same discipline as the Itoshima tier-3 record): the
  FY2022 card is extracted the same way and must reproduce the
  existing prefecture-route FY2022 record for Nago exactly.
- 経常収支比率: the card prints two values (with / without adding
  revenue-compensation and temporary fiscal-policy bonds to general
  revenue). The FY2022 cross-check shows the shiryou-shu record uses
  the "added" value (94.2), so FY2023 takes the added value (98.1),
  which also matches the prefecture's FY2023 comparison table.
- Printed '0' for rows the template stores as null-when-zero
  (諸支出金 / 前年度繰上充用金 / 失業対策事業費) is stored as null,
  matching the dataset-wide convention (no zero values exist for
  those keys in the shiryou-shu records).
- resident_population (R6.1.1 = 64,554) is taken from Okinawa
  Prefecture's FY2023 municipal fiscal comparison table (public
  primary source), because the card prints register population as
  of Mar 31 only. total_area_km2 (210.94) is the figure printed on
  the FY2023 card itself (the prefecture comparison table prints
  the later-revised 210.80; the FY2022 shiryou-shu record also
  carries 210.94, so the card basis is used for consistency).

Downloads went through full_run.fetch (per-host gate). Integration
reuses full_run.finalize. By Melnus."""
import json, os, re, sys, datetime, hashlib, shutil, subprocess

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr

SRC_DIR = os.path.join(BASE, 'sources_tier3', 'nago')
CARD_R5 = os.path.join(SRC_DIR, 'R5kessancard.pdf')
CARD_R4 = os.path.join(SRC_DIR, 'R4kessancard.pdf')
BUNSEKI = os.path.join(SRC_DIR, 'okinawa_r5_bunseki.pdf')
CARD_PAGE_URL = 'https://www.city.nago.okinawa.jp/municipal/2018120500056/'
CARD_R5_URL = CARD_PAGE_URL + 'file_contents/R5kessancard.pdf'
CARD_R4_URL = CARD_PAGE_URL + 'file_contents/R4kessancard.pdf'
BUNSEKI_URL = 'https://www.pref.okinawa.jp/_res/projects/default_project/_page_/001/034/700/r7_1-5.pdf'

# ---------------- bbox word extraction ----------------

def words_of(pdf):
    r = subprocess.run(['pdftotext', '-bbox', pdf, '-'],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f'pdftotext -bbox failed: {r.stderr[:200]}')
    out = []
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" '
            r'yMax="([\d.]+)">([^<]+)</word>', r.stdout):
        out.append({'x0': float(m.group(1)), 'y0': float(m.group(2)),
                    'x1': float(m.group(3)), 'y1': float(m.group(4)),
                    't': m.group(5)})
    return out

def numval(t):
    """'52,016,777' -> int; '－'/'-' -> None-marker; else 'not numeric'."""
    t = t.strip()
    if t in ('－', '-', '―'):
        return 0  # dash placeholder handled by caller via DASH set
    if re.fullmatch(r'[\d,]+', t):
        return int(t.replace(',', ''))
    return None

DASH = ('－', '-', '―')

def _in_half(w, half):
    return (w['x0'] < 370) if half == 'L' else (w['x0'] >= 370)

def row_amount(words, label, half, ytol=4.0, y_max=None):
    """First amount to the right of `label` on its row, within the
    given half ('L': x<370, 'R': x>=370). Returns int, or None when
    the printed value is a dash. Raises if the label is not unique.
    y_max restricts to the top block (the 収支状況 summary sits at
    the top right; a second 実質収支 appears in the public-enterprise
    block at the bottom)."""
    cands = [w for w in words if w['t'] == label and _in_half(w, half)
             and (y_max is None or w['y0'] < y_max)]
    if not cands:
        # Fallback: some total-row labels (歳入合計) are typeset as
        # individually spaced characters. Concatenate consecutive
        # same-row words in the half and look for the label string.
        rows = {}
        for w in words:
            if _in_half(w, half):
                rows.setdefault(round(w['y0'] / ytol), []).append(w)
        for key, ws in rows.items():
            ws.sort(key=lambda w: w['x0'])
            joined = ''.join(w['t'] for w in ws)
            i = joined.find(label)
            if i >= 0:
                # locate the word where the label ends
                acc = 0
                for w in ws:
                    acc += len(w['t'])
                    if acc >= i + len(label):
                        cands = [{'x0': ws[0]['x0'], 'x1': w['x1'],
                                  'y0': w['y0'], 't': label}]
                        break
                break
    if len(cands) != 1:
        raise ValueError(f'label {label} ({half}): {len(cands)} candidates')
    lab = cands[0]
    row = [w for w in words
           if abs(w['y0'] - lab['y0']) <= ytol and w['x0'] > lab['x1']
           and _in_half(w, half)]
    row.sort(key=lambda w: w['x0'])
    for w in row:
        if w['t'] in DASH:
            return None
        v = numval(w['t'])
        if v is not None:
            return v
    raise ValueError(f'no amount found for {label}')

REVENUE_LABELS = [
    '地方税', '地方譲与税', '利子割交付金', '配当割交付金',
    '株式等譲渡所得割交付金', '地方消費税交付金', 'ゴルフ場利用税交付金',
    '軽油引取税・自動車取得税交付金', '自動車税環境性能割交付金',
    '法人事業税交付金', '地方特例交付金', '地方交付税',
    '交通安全対策特別交付金', '分担金・負担金', '使用料', '手数料',
    '国庫支出金', '国有提供施設等所在市町村助成交付金', '都道府県支出金',
    '財産収入', '寄附金', '繰入金', '繰越金', '諸収入', '地方債',
]
NATURE_LABELS = {
    '人件費': 'personnel_thousand_yen', '扶助費': 'assistance_thousand_yen',
    '公債費': 'public_debt_thousand_yen', '物件費': 'goods_services_thousand_yen',
    '維持補修費': 'maintenance_thousand_yen',
    '補助費等': 'subsidies_etc_thousand_yen',
    '繰出金': 'transfers_out_thousand_yen',
    '積立金': 'reserve_funds_thousand_yen',
    '投資・出資金・貸付金': 'investments_loans_thousand_yen',
    '普通建設事業費': 'ordinary_construction_thousand_yen',
    '災害復旧事業費': 'disaster_recovery_thousand_yen',
    '失業対策事業費': 'unemployment_measures_thousand_yen',
    '前年度繰上充用金': 'prior_year_carryover_charge_thousand_yen',
}
PURPOSE_LABELS = {
    '議会費': 'assembly_thousand_yen', '総務費': 'general_affairs_thousand_yen',
    '民生費': 'welfare_thousand_yen', '衛生費': 'hygiene_thousand_yen',
    '労働費': 'labour_thousand_yen',
    '農林水産業費': 'agriculture_forestry_fisheries_thousand_yen',
    '商工費': 'commerce_industry_thousand_yen',
    '土木費': 'civil_engineering_thousand_yen',
    '消防費': 'fire_service_thousand_yen', '教育費': 'education_thousand_yen',
    '災害復旧費': 'disaster_recovery_thousand_yen',
    '公債費': 'public_debt_thousand_yen', '諸支出金': 'miscellaneous_thousand_yen',
    '前年度繰上充用金': 'prior_year_carryover_charge_thousand_yen',
}
ZERO_AS_NULL = ('miscellaneous_thousand_yen',
                'prior_year_carryover_charge_thousand_yen',
                'unemployment_measures_thousand_yen')

def layout_text(pdf):
    r = subprocess.run(['pdftotext', '-layout', pdf, '-'],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f'pdftotext failed: {r.stderr[:200]}')
    return r.stdout

def card_ratios(text):
    """(added, deducted) current-account ratios printed on the card."""
    added = deducted = None
    for line in text.splitlines():
        m = re.search(r'([\d.]+)%', line)
        if '一般財源に加算' in line and m:
            added = float(m.group(1))
        if '一般財源から控除' in line and m:
            deducted = float(m.group(1))
    return added, deducted

def extract_card(pdf):
    words = words_of(pdf)
    text = layout_text(pdf)
    rev = {lab: row_amount(words, lab, 'L') for lab in REVENUE_LABELS}
    rev_total = row_amount(words, '歳入合計', 'L')
    nature = {k: row_amount(words, lab, 'L')
              for lab, k in NATURE_LABELS.items()}
    purpose = {k: row_amount(words, lab, 'R')
               for lab, k in PURPOSE_LABELS.items()}
    summary = {
        'total_revenue_thousand_yen': row_amount(words, '歳入総額', 'R', y_max=150),
        'total_expenditure_thousand_yen': row_amount(words, '歳出総額', 'R', y_max=150),
        'real_balance_thousand_yen': row_amount(words, '実質収支', 'R', y_max=150),
        'standard_fiscal_scale_thousand_yen':
            row_amount(words, '標準財政規模', 'R'),
    }
    added, deducted = card_ratios(text)
    return {'revenue': rev, 'revenue_total': rev_total,
            'nature': nature, 'purpose': purpose, 'summary': summary,
            'ratio_added': added, 'ratio_deducted': deducted}

def check_breakdown(d, total, name):
    s = sum(v for v in d.values() if v is not None)
    assert s == total, f'{name}: sum {s} != total {total}'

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

    bdir = os.path.join(BASE, 'backup_pre_tier3_nago')
    os.makedirs(bdir, exist_ok=True)
    for fn in ('index.json', 'exceptions.json', 'exceptions.md', 'manifest.json'):
        shutil.copy2(os.path.join(BASE, fn), os.path.join(bdir, fn))
    shutil.copy2(os.path.join(BASE, 'data', 'FY2023-settlement_okinawa.json'),
                 os.path.join(bdir, 'FY2023-settlement_okinawa.json'))
    print(f'backup -> {bdir}', flush=True)

    # ---- cross-check: FY2022 card vs existing route record ----
    fy22 = [r for r in json.load(open(os.path.join(
        BASE, 'data', 'FY2022-settlement_okinawa.json'))) if r['area'] == '名護市'][0]
    c22 = extract_card(CARD_R4)
    check_breakdown(c22['nature'], fy22['total_expenditure_thousand_yen'], 'FY22 nature')
    check_breakdown(c22['purpose'], fy22['total_expenditure_thousand_yen'], 'FY22 purpose')
    assert sum(v for v in c22['revenue'].values() if v is not None) == \
        c22['revenue_total'] == fy22['total_revenue_thousand_yen']
    for k, v in fy22['expenditure_by_nature'].items():
        got = c22['nature'].get(k)
        assert (got if got != 0 or k not in ZERO_AS_NULL else None) == v or \
               (got == 0 and v is None and k in ZERO_AS_NULL), (k, got, v)
    for k, v in fy22['expenditure_by_purpose'].items():
        got = c22['purpose'].get(k)
        assert (got if got != 0 or k not in ZERO_AS_NULL else None) == v or \
               (got == 0 and v is None and k in ZERO_AS_NULL), (k, got, v)
    for k in ('total_revenue_thousand_yen', 'total_expenditure_thousand_yen',
              'real_balance_thousand_yen', 'standard_fiscal_scale_thousand_yen'):
        assert c22['summary'][k] == fy22[k], (k, c22['summary'][k], fy22[k])
    assert c22['ratio_added'] == fy22['current_account_ratio'], \
        (c22['ratio_added'], fy22['current_account_ratio'])
    print('cross-check FY2022 card == route record: OK '
          f"(ratio added {c22['ratio_added']} == record; "
          f"deducted would be {c22['ratio_deducted']})", flush=True)

    # ---- FY2023 extraction ----
    c23 = extract_card(CARD_R5)
    tot_rev = c23['summary']['total_revenue_thousand_yen']
    tot_exp = c23['summary']['total_expenditure_thousand_yen']
    assert (tot_rev, tot_exp) == (52016777, 49367230), (tot_rev, tot_exp)
    assert sum(v for v in c23['revenue'].values() if v is not None) == \
        c23['revenue_total'] == tot_rev
    check_breakdown(c23['nature'], tot_exp, 'FY23 nature')
    check_breakdown(c23['purpose'], tot_exp, 'FY23 purpose')
    print('FY2023 card breakdowns sum to totals: OK', flush=True)

    # indicators from the card's indicator block (layout text regexes)
    text5 = layout_text(CARD_R5)
    def grab(pat):
        m = re.search(pat, text5)
        assert m, pat
        return m.group(1)
    fci = float(grab(r'財政力指数\s*R\d+～R\d+\s+([\d.]+)'))
    debt = float(grab(r'実質公債費比率（％）\s+([\d.]+)'))
    burden = float(grab(r'将来負担比率（％）\s+([\d.]+)'))
    assert (fci, debt, burden) == (0.45, 6.4, 32.1), (fci, debt, burden)
    ratio = c23['ratio_added']
    assert ratio == 98.1, ratio

    # prefecture comparison table: resident population + confirmations
    btext = layout_text(BUNSEKI)
    seg = btext[btext.find('沖縄県名護市'):]
    seg = seg[:seg.find('市町村財政比較分析表', 10)] if '市町村財政比較分析表' in seg[10:] else seg[:4000]
    resident_population = int(re.search(
        r'人\s*口\s+([\d,]+)\s+人\(R6\.1\.1現在\)', seg).group(1).replace(',', ''))
    assert resident_population == 64554, resident_population
    assert '210.80' in seg and '98.1' in seg
    print('prefecture comparison table: resident_population 64,554 '
          '(R6.1.1) confirmed', flush=True)

    nature = dict(c23['nature'])
    purpose = dict(c23['purpose'])
    for d in (nature, purpose):
        for k in ZERO_AS_NULL:
            if d.get(k) == 0:
                d[k] = None

    rec = {
        'prefecture': '沖縄県',
        'area': '名護市',
        'declared_fiscal_year': 2023,
        'total_revenue_thousand_yen': tot_rev,
        'total_expenditure_thousand_yen': tot_exp,
        'real_balance_thousand_yen': c23['summary']['real_balance_thousand_yen'],
        'standard_fiscal_scale_thousand_yen':
            c23['summary']['standard_fiscal_scale_thousand_yen'],
        'financial_capability_index': fci,
        'current_account_ratio': ratio,
        'real_debt_service_ratio': debt,
        'future_burden_ratio': burden,
        'census_population': 63554,
        'resident_population': resident_population,
        'resident_population_reiwa_year': 2024,
        'total_area_km2': 210.94,
        'households': 28453,
        'expenditure_by_nature': nature,
        'expenditure_by_purpose': purpose,
        'source_tier': 3,
        'source_document_type': '決算カード',
        'source_document_title': '令和5年度名護市決算カード',
        'source_note': (
            'Tier-3 record built from Nago City\'s own published '
            'FY2023 settlement card (決算カード PDF), because the '
            'prefecture-route file is partial (last three sheets '
            'only). Figures transcribed as published; no hand '
            'correction. Cross-check: the same extraction applied '
            'to the city\'s FY2022 card reproduces the existing '
            'prefecture-route FY2022 record exactly (totals, all '
            'breakdown rows, indicators). current_account_ratio '
            'uses the card\'s "bonds added to general revenue" '
            'value (98.1), the convention the shiryou-shu records '
            'use (FY2022: card 94.2 added / 95.5 deducted, record '
            '94.2); it also matches Okinawa Prefecture\'s FY2023 '
            'comparison table. resident_population (R6.1.1) is '
            'from that prefecture comparison table, because the '
            'card prints register population as of Mar 31 only. '
            'total_area_km2 (210.94) is the figure printed on the '
            'FY2023 card; the prefecture comparison table prints '
            'the later-revised 210.80. Printed zeros for '
            'miscellaneous / prior-year carryover charge follow '
            'the shiryou-shu convention (null).'),
        'population_sources': {
            'resident_population': BUNSEKI_URL,
            'census_population_and_households':
                'city settlement card (2020 census figures printed on it)',
        },
        '_source_url': CARD_R5_URL,
        '_source_name': 'R5kessancard.pdf',
    }
    v = fr.validate(rec, 'pdf_text_layer')
    print('record built; local validation =', v, flush=True)
    assert v['purpose_sum_ok'] and v['nature_sum_ok'] and v['required_fields_ok'], v

    for url, path in ((CARD_R5_URL, CARD_R5), (CARD_R4_URL, CARD_R4),
                      (BUNSEKI_URL, BUNSEKI)):
        state['downloads'][url] = {
            'path': path, 'status': 'ok', 'pref_hint': '沖縄県',
            'size': os.path.getsize(path),
            'note': 'tier3: city settlement card / prefecture comparison table'}
    state['parsed'][CARD_R5_URL] = {'records': [rec], 'pref_hint': '沖縄県'}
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

    data = json.load(open(os.path.join(BASE, 'data', 'FY2023-settlement_okinawa.json')))
    mine = [r for r in data if r['area'] == '名護市']
    assert len(mine) == 1, len(mine)
    print('integrated record validation:', mine[0]['validation'], flush=True)
    print('municipality_code:', mine[0].get('municipality_code'), flush=True)

    result = {
        'date': datetime.date.today().isoformat(),
        'target': {'prefecture': '沖縄県', 'municipality': '名護市',
                   'fiscal_year': 2023},
        'source': {
            'tier': 3, 'document_type': '決算カード',
            'title': '令和5年度名護市決算カード',
            'page_url': CARD_PAGE_URL, 'file_url': CARD_R5_URL,
            'stored_pdf': 'sources_tier3/nago/R5kessancard.pdf',
            'md5': hashlib.md5(open(CARD_R5, 'rb').read()).hexdigest(),
        },
        'cross_check_fy2022': {
            'card_url': CARD_R4_URL,
            'result': ('FY2022 card extraction reproduces the existing '
                       'prefecture-route FY2022 record exactly '
                       '(totals, breakdowns, indicators); '
                       'current_account_ratio convention = "added" '
                       'value (94.2, not 95.5)'),
        },
        'record': mine[0],
        'revenue_breakdown_thousand_yen': c23['revenue'],
        'revenue_breakdown_sum_ok': True,
        'population': {
            'resident_population': resident_population, 'as_of': '2024-01-01',
            'source': BUNSEKI_URL,
            'census_population': 63554, 'households': 28453,
            'census_source': 'city settlement card (2020 census)',
        },
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705,
        'coverage_pct': round(after_total / 8705 * 100, 2),
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'exceptions_after': len(exceptions),
    }
    json.dump(result, open(os.path.join(BASE, 'tier3_nago_result.json'), 'w'),
              ensure_ascii=False, indent=1)

    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    manifest['tier3_nago_fy2023'] = {
        'date': result['date'],
        'scope': ('Single tier-3 record: Nago City FY2023, built from '
                  'the city-published settlement card (決算カード) '
                  'because the prefecture-route file is partial.'),
        'correction': ('round3_individual_check judged Nago as '
                       'publishing only newsletter overviews; the '
                       'city in fact publishes per-year settlement '
                       'cards. A correction note was appended to '
                       'round3_individual_check.md.'),
        'source': result['source'],
        'cross_check_fy2022': result['cross_check_fy2022'],
        'validation': mine[0]['validation'],
        'revenue_breakdown_sum_ok': True,
        'population': result['population'],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705, 'coverage_pct': result['coverage_pct'],
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'files': ['src/tier3_nago.py', 'tier3_nago_result.json',
                  'sources_tier3/nago/'],
        'backup': 'backup_pre_tier3_nago/',
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)
    print('manifest tier3_nago_fy2023 appended; tier3_nago_result.json written',
          flush=True)

if __name__ == '__main__':
    main()
