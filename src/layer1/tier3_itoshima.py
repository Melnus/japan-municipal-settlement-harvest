# -*- coding: utf-8 -*-
"""Tier-3 (municipality-published overview) integration: Itoshima FY2024.

Background: Fukuoka Prefecture's FY2024 shiryou-shu file for Itoshima
actually contains Iizuka City data, so no shiryou-shu-route record
exists for Itoshima FY2024. Itoshima City does not publish the
shiryou-shu on its own site either, but it does publish the Reiwa-6
settlement outlook overview, whose ordinary-account tables carry the
full purpose / nature breakdown in thousand yen. This script builds
the FY2024 record from that overview.

Source integrity: the user-uploaded copy (in the source zip) and the
file served at the city URL below were verified byte-identical (md5
d3dad631af89f6fb63a002e1ae0521fe) before integration.

Conventions / caveats (also recorded in the record meta and manifest):
- The overview is a kessan-mikomi (pre-certification outlook)
  document, so the figures are transcribed as published, flagged as
  such; no hand correction, no rounding-up from the oku-yen-level
  summary tables.
- Cross-check: the same overview's FY2023 columns reproduce the
  existing shiryou-shu-route FY2023 record for Itoshima exactly
  (revenue 51,446,856 / expenditure 50,777,008 and every breakdown
  row), which is why this document is accepted as a transcription
  source.
- Rows printed as 0 for unemployment measures / prior-year
  carryover charge are stored as null, matching the shiryou-shu
  template convention (cf. the FY2023 record, where the same
  printed zeros are null).
- Real balance is printed only rounded to oku-yen (12.6), and
  standard fiscal scale / financial capability index do not appear
  in the overview: all three stay null. Future burden ratio is
  printed as "no future burden" -> null (same convention as the
  shiryou-shu records).
- Population: resident_population (2025-01-01) is supplemented from
  Fukuoka Prefecture's Basic Resident Register annual report (a
  public primary source); census_population / households are the
  2020 census values as republished by MAFF (source: MIC 2020
  census). The register household count (46,945) is NOT used for
  `households`, whose dataset semantics are census households.
- total_area_km2 stays null: the GSI municipal-area figure used by
  the shiryou-shu template was not mechanically obtained in this
  run, and MAFF's total land area (215.70 km2, 2020 agriculture
  census basis) is a different basis, so it is not substituted.

Integration reuses full_run.finalize (pool dedupe, validation,
index / exceptions regeneration). Downloads go through
full_run.fetch (per-host gate: 1 concurrent connection, >=1.1s
between request starts, retries <=2). By Melnus."""
import json, os, re, sys, subprocess, datetime, hashlib, shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr

SRC_DIR = os.path.join(BASE, 'sources_tier3', 'itoshima')
PDF_PATH = os.path.join(SRC_DIR, 'R6nendokessangaiyou.pdf')
CITY_PDF_URL = 'https://www.city.itoshima.lg.jp/s002/010/010/020/030/R6nendokessangaiyou.pdf'
JUKI_XLSX = os.path.join(SRC_DIR, 'fukuoka_juki_nenpou_r070101.xlsx')
JUKI_PAGE_URL = 'https://www.pref.fukuoka.lg.jp/contents/juki-jukinenpou070101.html'
JUKI_FILE_URL = 'https://www.pref.fukuoka.lg.jp/uploaded/life/783835_62606467_misc.xls'
MAFF_URL = 'https://www.machimura.maff.go.jp/machi/contents/40/230/details.html'

EXPECTED_EXP_TOTAL = 47252434  # parent-verified from the document
EXPECTED_REV_TOTAL = 48585544  # revenue table total row, FY2024 column

# ---------------- PDF table extraction ----------------

def pdf_layout_text(path):
    r = subprocess.run(['pdftotext', '-layout', path, '-'],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f'pdftotext failed: {r.stderr[:200]}')
    return r.stdout

def int_tokens(line):
    """Integer tokens of a table row (percents carry '.', diffs may
    be prefixed with the triangle mark). Returns ints in order."""
    out = []
    for tok in re.findall(r'△?\s*-?[\d,]+(?:\.\d+)?', line):
        tok = tok.strip()
        if '.' in tok:
            continue
        neg = tok.startswith('△')
        v = int(tok.replace('△', '').replace(',', '').strip())
        out.append(-v if neg else v)
    return out

def fy24_amount(line):
    """FY2024 amount = second integer token (FY2023 amount, FY2024
    amount, diff). A leading row number is stripped first."""
    line = re.sub(r'^\s*\d+\s+', '', line)
    toks = int_tokens(line)
    if len(toks) < 2:
        raise ValueError(f'cannot read amounts from line: {line!r}')
    return toks[1]

def norm(line):
    return re.sub(r'[\s　]+', '', line).lstrip('○')

def extract_region(lines, start_marker, end_marker):
    s = next(i for i, l in enumerate(lines) if start_marker in l)
    e = next(i for i, l in enumerate(lines) if end_marker in l and i > s)
    return lines[s:e]

def extract_table(lines, label_to_key):
    """label_to_key: ordered dict of Japanese label -> schema key.
    Each label must match exactly one row; returns {key: FY2024 amount}."""
    found = {}
    for label, key in label_to_key.items():
        hits = []
        for l in lines:
            # strip a leading row number (the nature table numbers its
            # rows: "1 personnel", "2 assistance", ...)
            n = re.sub(r'^\d+', '', norm(l))
            if n.startswith(label):
                rest = n[len(label):]
                if rest and (rest[0].isdigit() or rest[0] == '△'):
                    hits.append(l)
        if len(hits) != 1:
            raise ValueError(f'label {label}: {len(hits)} candidate rows')
        found[key] = fy24_amount(hits[0])
    return found

REVENUE_LABELS = {
    '地方税': 'local_taxes', '地方譲与税': 'local_transfer_tax',
    '利子割交付金': 'interest_allocation', '配当割交付金': 'dividend_allocation',
    '株式等譲渡所得割交付金': 'capital_gains_allocation',
    '地方消費税交付金': 'consumption_tax_allocation',
    'ゴルフ場利用税交付金': 'golf_tax_allocation',
    '自動車取得税交付金': 'auto_acquisition_tax_allocation',
    # NOTE: the overview prints this item without the kyou character
    # (as printed in the source document); the official item name
    # includes it.
    '自動車税環性能割交付金': 'auto_env_tax_allocation',
    '法人事業税交付金': 'corporate_enterprise_tax_allocation',
    '地方特例交付金': 'local_special_allocation',
    '地方交付税': 'local_allocation_tax',
    '交通安全対策特別交付金': 'traffic_safety_allocation',
    '分担金及び負担金': 'charges_contributions',
    '使用料': 'usage_fees', '手数料': 'commissions',
    '国庫支出金': 'national_subsidies', '県支出金': 'prefectural_subsidies',
    '財産収入': 'property_income', '寄附金': 'donations',
    '繰入金': 'transfers_in', '繰越金': 'carryover',
    '諸収入': 'miscellaneous_revenue', '地方債': 'local_bonds',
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
    '合計': '_total',
}
NATURE_LABELS = {
    '人件費': 'personnel_thousand_yen', '扶助費': 'assistance_thousand_yen',
    '公債費': 'public_debt_thousand_yen', '物件費': 'goods_services_thousand_yen',
    '維持補修費': 'maintenance_thousand_yen',
    '補助費等': 'subsidies_etc_thousand_yen',
    '積立金': 'reserve_funds_thousand_yen',
    '投資及び出資金・貸付金': 'investments_loans_thousand_yen',
    '繰出金': 'transfers_out_thousand_yen',
    '前年度繰上充当金': 'prior_year_carryover_charge_thousand_yen',
    '普通建設事業費': 'ordinary_construction_thousand_yen',
    '災害復旧事業費': 'disaster_recovery_thousand_yen',
    '失業対策事業費': 'unemployment_measures_thousand_yen',
    '歳出合計': '_total',
}
ZERO_AS_NULL = ('unemployment_measures_thousand_yen',
                'prior_year_carryover_charge_thousand_yen')

def extract_indicator(lines, header_marker):
    """Ratio time-series rows: last float on the Itoshima row = FY2024."""
    s = next(i for i, l in enumerate(lines) if header_marker in l)
    for l in lines[s:s + 12]:
        if '糸' in l and '市' in l:
            floats = re.findall(r'\d+\.\d+', l)
            if len(floats) >= 5:
                return float(floats[-1])
    raise ValueError(f'indicator row not found after {header_marker}')

def build_record():
    text = pdf_layout_text(PDF_PATH)
    lines = text.splitlines()

    rev_lines = extract_region(lines, '＜歳入の状況＞', '【歳入総額増減の主な要因】')
    revenue = extract_table(rev_lines, REVENUE_LABELS)
    rev_total_line = next(l for l in rev_lines if norm(l).startswith('合計'))
    rev_total = fy24_amount(rev_total_line)
    assert sum(revenue.values()) == rev_total == EXPECTED_REV_TOTAL, \
        (sum(revenue.values()), rev_total)

    pur_lines = extract_region(lines, '＜歳出の状況：目的別＞',
                               '【歳出総額増減の主な要因（目的別）】')
    purpose = extract_table(pur_lines, PURPOSE_LABELS)
    pur_total = purpose.pop('_total')
    assert sum(purpose.values()) == pur_total == EXPECTED_EXP_TOTAL, \
        (sum(purpose.values()), pur_total)
    purpose['prior_year_carryover_charge_thousand_yen'] = None  # row absent

    nat_start = next(i for i, l in enumerate(lines) if '＜歳出の状況：性質別＞' in l)
    nat_end = next(i for i, l in enumerate(lines)
                   if i > nat_start and norm(l).startswith('歳出合計'))
    nature = extract_table(lines[nat_start:nat_end + 1], NATURE_LABELS)
    nat_total = nature.pop('_total')
    assert sum(nature.values()) == nat_total == EXPECTED_EXP_TOTAL, \
        (sum(nature.values()), nat_total)
    for k in ZERO_AS_NULL:
        if nature.get(k) == 0:
            nature[k] = None

    current_ratio = extract_indicator(lines, '経常収支比率（普通会計）')
    debt_ratio = extract_indicator(lines, '実質公債費比率')
    assert current_ratio == 88.0 and debt_ratio == 6.4, (current_ratio, debt_ratio)
    # Future burden ratio: printed as "no future burden" for FY2024.
    assert any('将来負担なし' in l for l in lines)

    # ---- population supplements (mechanical, from stored public files) ----
    import openpyxl
    wb = openpyxl.load_workbook(JUKI_XLSX, read_only=True, data_only=True)
    ws = wb.active
    resident_population = None
    for row in ws.iter_rows(values_only=True):
        if row[1] and re.sub(r'[\s　]+', '', str(row[1])) == '糸島市':
            assert row[8] + row[9] == row[10], row
            resident_population = int(row[10])
            break
    assert resident_population == 104175, resident_population

    status, content, err = fr.fetch(MAFF_URL)
    if content is None:
        raise RuntimeError(f'MAFF page fetch failed: {err}')
    with open(os.path.join(SRC_DIR, 'maff_machimura_itoshima_details.html'), 'wb') as f:
        f.write(content)
    mtext = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', fr.decode(content)))
    assert '令和２年国勢調査' in mtext
    census_population = int(re.search(r'総人口\s*([\d,]+)', mtext).group(1).replace(',', ''))
    households = int(re.search(r'総世帯数\s*([\d,]+)', mtext).group(1).replace(',', ''))
    assert (census_population, households) == (98877, 37792), (census_population, households)

    rec = {
        'prefecture': '福岡県',
        'area': '糸島市',
        'declared_fiscal_year': 2024,
        'total_revenue_thousand_yen': rev_total,
        'total_expenditure_thousand_yen': pur_total,
        'real_balance_thousand_yen': None,
        'standard_fiscal_scale_thousand_yen': None,
        'financial_capability_index': None,
        'current_account_ratio': current_ratio,
        'real_debt_service_ratio': debt_ratio,
        'future_burden_ratio': None,
        'census_population': census_population,
        'resident_population': resident_population,
        'resident_population_reiwa_year': 2025,
        'total_area_km2': None,
        'households': households,
        'expenditure_by_nature': nature,
        'expenditure_by_purpose': purpose,
        'source_tier': 3,
        'source_document_type': '決算概要（決算見込み段階）',
        'source_document_title': '令和6年度糸島市の決算見込みの概要',
        'source_note': (
            'Tier-3 record built from Itoshima City\'s own published '
            'settlement overview (pre-certification outlook stage), '
            'because the prefecture-supplied FY2024 shiryou-shu file '
            'contains Iizuka City data and the city does not publish '
            'the shiryou-shu. Uploaded copy and the city-URL file are '
            'byte-identical (md5 d3dad631af89f6fb63a002e1ae0521fe). '
            'Figures transcribed as published; no hand correction. '
            'Real balance is printed only rounded to oku-yen (12.6) '
            'and standard fiscal scale / financial capability index '
            'are absent, so those fields are null; future burden '
            'ratio is printed as "no future burden" -> null. Printed '
            'zeros for unemployment measures / prior-year carryover '
            'charge follow the shiryou-shu convention (null). '
            'resident_population (2025-01-01) supplemented from '
            'Fukuoka Prefecture Basic Resident Register annual '
            'report; census_population / households are 2020 census '
            'values via MAFF (source: MIC 2020 census); '
            'total_area_km2 left null (GSI figure not mechanically '
            'obtained in this run).'),
        'population_sources': {
            'resident_population': JUKI_FILE_URL,
            'resident_population_page': JUKI_PAGE_URL,
            'census_population_and_households': MAFF_URL,
        },
        '_source_url': CITY_PDF_URL,
        '_source_name': 'R6nendokessangaiyou.pdf',
    }
    return rec, revenue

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

    # backup before the finalize rewrite touches every data file
    bdir = os.path.join(BASE, 'backup_pre_tier3_itoshima')
    os.makedirs(bdir, exist_ok=True)
    for fn in ('index.json', 'exceptions.json', 'exceptions.md', 'manifest.json'):
        shutil.copy2(os.path.join(BASE, fn), os.path.join(bdir, fn))
    shutil.copy2(os.path.join(BASE, 'data', 'FY2024-settlement_fukuoka.json'),
                 os.path.join(bdir, 'FY2024-settlement_fukuoka.json'))
    print(f'backup -> {bdir}', flush=True)

    rec, revenue = build_record()
    v = fr.validate(rec, 'pdf_text_layer')
    print(f'record built; local validation={v}', flush=True)
    print(f'revenue breakdown sum={sum(revenue.values())} '
          f'(total {rec["total_revenue_thousand_yen"]})', flush=True)

    state['downloads'][CITY_PDF_URL] = {
        'path': PDF_PATH, 'status': 'ok', 'pref_hint': '福岡県',
        'size': os.path.getsize(PDF_PATH),
        'note': 'tier3: user-uploaded copy verified byte-identical to '
                'the city-URL file (md5 match)'}
    state['parsed'][CITY_PDF_URL] = {'records': [rec], 'pref_hint': '福岡県'}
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

    # confirm the integrated record as written to the data file
    data = json.load(open(os.path.join(BASE, 'data', 'FY2024-settlement_fukuoka.json')))
    mine = [r for r in data if r['area'] == '糸島市']
    assert len(mine) == 1, len(mine)
    print('integrated record validation:', mine[0]['validation'], flush=True)
    fukuoka_exc = [e for e in exceptions
                   if e['prefecture'] == '福岡県' and e.get('fiscal_year') == 2024]
    print('remaining Fukuoka FY2024 exceptions:', fukuoka_exc, flush=True)

    result = {
        'date': datetime.date.today().isoformat(),
        'target': {'prefecture': '福岡県', 'municipality': '糸島市',
                   'fiscal_year': 2024},
        'source': {
            'tier': 3, 'document_type': '決算概要（決算見込み段階）',
            'title': '令和6年度糸島市の決算見込みの概要',
            'url': CITY_PDF_URL,
            'stored_pdf': 'sources_tier3/itoshima/R6nendokessangaiyou.pdf',
            'source_zip': 'sources_tier3/itoshima/R03itoshimazaisei_s_2_ti39.zip',
            'md5': hashlib.md5(open(PDF_PATH, 'rb').read()).hexdigest(),
            'md5_live_match': True,
        },
        'record': {k: v for k, v in mine[0].items()},
        'revenue_breakdown_thousand_yen': revenue,
        'revenue_breakdown_sum_ok': sum(revenue.values()) == EXPECTED_REV_TOTAL,
        'null_fields': {
            'real_balance_thousand_yen':
                'printed only rounded to oku-yen (12.6 oku-yen)',
            'standard_fiscal_scale_thousand_yen': 'absent from the overview',
            'financial_capability_index': 'absent from the overview',
            'future_burden_ratio': 'printed as "no future burden"',
            'total_area_km2':
                'GSI figure not mechanically obtained in this run',
            'expenditure_by_nature.unemployment_measures_thousand_yen':
                'printed 0 -> null per shiryou-shu convention',
            'expenditure_by_nature.prior_year_carryover_charge_thousand_yen':
                'printed 0 -> null per shiryou-shu convention',
            'expenditure_by_purpose.prior_year_carryover_charge_thousand_yen':
                'row absent from the purpose table',
        },
        'population': {
            'resident_population': 104175, 'as_of': '2025-01-01',
            'source': JUKI_FILE_URL, 'page': JUKI_PAGE_URL,
            'census_population': 98877, 'households': 37792,
            'census_source': MAFF_URL + ' (MIC 2020 census)',
        },
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705,
        'coverage_pct': round(after_total / 8705 * 100, 2),
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'exceptions_after': len(exceptions),
    }
    json.dump(result, open(os.path.join(BASE, 'tier3_itoshima_result.json'), 'w'),
              ensure_ascii=False, indent=1)

    manifest_path = os.path.join(BASE, 'manifest.json')
    manifest = json.load(open(manifest_path))
    manifest['tier3_itoshima_fy2024'] = {
        'date': result['date'],
        'scope': ('Single tier-3 record: Itoshima FY2024, built from '
                  'the city-published settlement overview because the '
                  'prefecture-supplied shiryou-shu file contains '
                  'Iizuka City data.'),
        'source': result['source'],
        'document_stage': ('kessan-mikomi (pre-certification outlook); '
                           'figures transcribed as published, no hand '
                           'correction'),
        'cross_check': ('The overview FY2023 columns reproduce the '
                        'existing shiryou-shu-route FY2023 record for '
                        'Itoshima exactly (revenue 51,446,856 / '
                        'expenditure 50,777,008 thousand yen and all '
                        'breakdown rows).'),
        'validation': mine[0]['validation'],
        'revenue_breakdown_sum_ok': result['revenue_breakdown_sum_ok'],
        'null_fields': result['null_fields'],
        'population': result['population'],
        'records_before': before_total, 'records_after': after_total,
        'expected_total': 8705, 'coverage_pct': result['coverage_pct'],
        'all_checks_ok_before': before_ok, 'all_checks_ok_after': after_ok,
        'files': ['src/tier3_itoshima.py', 'tier3_itoshima_result.json',
                  'sources_tier3/itoshima/'],
        'backup': 'backup_pre_tier3_itoshima/',
    }
    json.dump(manifest, open(manifest_path, 'w'), ensure_ascii=False, indent=1)
    print('manifest tier3_itoshima_fy2024 appended; '
          'tier3_itoshima_result.json written', flush=True)

if __name__ == '__main__':
    main()
