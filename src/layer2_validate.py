# -*- coding: utf-8 -*-
"""Validation for the Layer-2 Kashiwa pilot.

1) Internal arithmetic: setsu sums vs moku totals, moku sums vs the printed
   項合計/款合計 rows of the settlement book.
2) Cross-check against the Layer-1 record (layer1/FY2024-settlement_chiba.json,
   Kashiwa, 普通会計 basis): per-款 vs 目的別, and a 節->性質別 reconstruction
   vs 性質別. Differences are recorded as-is; the two bases differ
   （一般会計 vs 普通会計） so exact agreement is NOT expected. By Melnus.
"""
import json, os

BASE = os.path.join(os.path.dirname(__file__), '..')
L2 = json.load(open(os.path.join(BASE, 'layer2', 'FY2024-layer2_kashiwa.json')))
L1 = json.load(open(os.path.join(BASE, 'data', 'FY2024-settlement_chiba.json')))
L1RECS = L1['records'] if isinstance(L1, dict) else L1
L1REC = [r for r in L1RECS if r.get('area') == '柏市'][0]

def ky(v):  # yen -> thousand yen, rounded to nearest
    return None if v is None else int(round(v / 1000.0))

# ---------- internal QA ----------
def internal(kans, printed_kou, printed_kan):
    moku_bad, kou_rows, kan_rows = [], [], []
    for kan in kans:
        ksum = 0
        for kou in kan['kous']:
            msum = 0
            for m in kou['mokus']:
                ss = sum((x['spent_yen'] if 'spent_yen' in x else x['assessed_yen']) or 0
                         for x in m['setsus'])
                mv = (m['spent_yen'] if 'spent_yen' in m else m['assessed_yen']) or 0
                if ss != mv:
                    moku_bad.append({'kan': kan['name'], 'kou': kou['name'],
                                     'moku': m['name'], 'moku_value': mv, 'setsu_sum': ss,
                                     'diff': mv - ss})
                msum += mv
            t = printed_kou.get(f"{kan['no']}-{kou['no']}")
            kou_rows.append({'kan': kan['name'], 'kou': kou['name'],
                             'parsed_sum': msum,
                             'printed_total': (t or {}).get('C'),
                             'diff': None if not t else msum - (t.get('C') or 0)})
            ksum += msum
        t = printed_kan.get(str(kan['no']))
        kan_rows.append({'kan': kan['name'], 'parsed_sum': ksum,
                         'printed_total': (t or {}).get('C'),
                         'diff': None if not t else ksum - (t.get('C') or 0)})
    return moku_bad, kou_rows, kan_rows

exp = L2['expenditure']; rev = L2['revenue']
pt = L2['printed_totals']
# shape() renamed keys: expenditure uses spent_yen; adapt internal() input
exp_bad, exp_kou, exp_kan = internal(exp, pt['expenditure_kou'], pt['expenditure_kan'])
rev_bad, rev_kou, rev_kan = internal(rev, pt['revenue_kou'], pt['revenue_kan'])

# ---------- coverage ----------
def coverage(kans, key):
    tot = sum((m[key] or 0) for k in kans for ko in k['kous'] for m in ko['mokus'])
    stot = sum((x[key] or 0) for k in kans for ko in k['kous'] for m in ko['mokus'] for x in m['setsus'])
    nmoku = sum(1 for k in kans for ko in k['kous'] for m in ko['mokus'])
    nsetsu = sum(1 for k in kans for ko in k['kous'] for m in ko['mokus'] for x in m['setsus'])
    return {'total_yen': tot, 'setsu_total_yen': stot,
            'setsu_coverage_pct': (100.0 * stot / tot) if tot else None,
            'moku_count': nmoku, 'setsu_count': nsetsu}

cov_exp = coverage(exp, 'spent_yen')
cov_rev = coverage(rev, 'assessed_yen')

# ---------- Layer-1 comparison: 款 vs 目的別 ----------
PURPOSE = {'議会費': 'assembly', '総務費': 'general_affairs', '民生費': 'welfare',
           '衛生費': 'hygiene', '労働費': 'labour', '農林水産業費': 'agriculture_forestry_fisheries',
           '商工費': 'commerce_industry', '土木費': 'civil_engineering',
           '消防費': 'fire_service', '教育費': 'education', '災害復旧費': 'disaster_recovery',
           '公債費': 'public_debt', '諸支出金': 'miscellaneous',
           '前年度繰上充用金': 'prior_year_carryover_charge'}
purpose_rows = []
for kan in exp:
    s = sum((m['spent_yen'] or 0) for ko in kan['kous'] for m in ko['mokus'])
    key = PURPOSE.get(kan['name'])
    l1 = L1REC['expenditure_by_purpose'].get(f'{key}_thousand_yen') if key else None
    purpose_rows.append({'kan': kan['name'], 'layer2_general_account_ky': ky(s),
                         'layer1_ordinary_account_ky': l1,
                         'diff_ky': None if l1 is None else ky(s) - l1})

# ---------- Layer-1 comparison: 節 -> 性質別 reconstruction ----------
def nature_of(setsu_name, kan_name):
    n = setsu_name.replace(' ', '').replace('、', '，')
    if n.startswith(('報酬', '給料', '職員手当', '共済費', '災害補償', '恩給')):
        return 'personnel'
    if n.startswith('扶助費'): return 'assistance'
    if n.startswith('償還金'):
        return 'public_debt' if kan_name == '公債費' else 'subsidies_etc'
    if n.startswith(('報償費', '旅費', '交際費', '需用費', '役務費', '委託料',
                     '使用料及', '原材料費', '備品購入')):
        return 'goods_services'
    if n.startswith(('負担金', '補償', '公課費')):
        return 'subsidies_etc'
    if n.startswith('積立金'): return 'reserve_funds'
    if n.startswith(('投資及び出資金', '貸付金')): return 'investments_loans'
    if n.startswith('繰出金'): return 'transfers_out'
    if n.startswith(('工事請負', '公有財産購入')):
        return 'disaster_recovery' if kan_name == '災害復旧費' else 'ordinary_construction'
    if n.startswith('予備費'): return 'contingency'
    return 'unmapped'

from collections import defaultdict
agg = defaultdict(int); unmapped = []
for kan in exp:
    for ko in kan['kous']:
        for m in ko['mokus']:
            for x in m['setsus']:
                cat = nature_of(x['name'], kan['name'])
                if cat == 'unmapped':
                    unmapped.append({'kan': kan['name'], 'moku': m['name'],
                                     'setsu': x['name'], 'spent_yen': x['spent_yen']})
                agg[cat] += x['spent_yen'] or 0
nature_rows = []
for cat, l1key in [('personnel', 'personnel'), ('assistance', 'assistance'),
                   ('public_debt', 'public_debt'), ('goods_services', 'goods_services'),
                   ('maintenance', 'maintenance'), ('subsidies_etc', 'subsidies_etc'),
                   ('transfers_out', 'transfers_out'), ('reserve_funds', 'reserve_funds'),
                   ('investments_loans', 'investments_loans'),
                   ('ordinary_construction', 'ordinary_construction'),
                   ('disaster_recovery', 'disaster_recovery')]:
    l1 = L1REC['expenditure_by_nature'].get(f'{l1key}_thousand_yen')
    v = ky(agg.get(cat, 0)) if cat in agg else None
    nature_rows.append({'category': cat, 'layer2_reconstructed_ky': v,
                        'layer1_ky': l1,
                        'diff_ky': None if (v is None or l1 is None) else v - l1})

out = {
    'internal_qa': {
        'expenditure_moku_mismatches': exp_bad,
        'expenditure_kou_vs_printed': exp_kou,
        'expenditure_kan_vs_printed': exp_kan,
        'revenue_moku_mismatches': rev_bad,
        'revenue_kou_vs_printed': rev_kou,
        'revenue_kan_vs_printed': rev_kan,
    },
    'coverage': {'expenditure': cov_exp, 'revenue': cov_rev},
    'layer1_comparison': {
        'total': {'layer2_general_account_ky': ky(cov_exp['total_yen']),
                  'layer1_ordinary_account_ky': L1REC['total_expenditure_thousand_yen'],
                  'diff_ky': ky(cov_exp['total_yen']) - L1REC['total_expenditure_thousand_yen']},
        'revenue_total': {'layer2_collected_ky': ky(sum((m['collected_yen'] or 0) for k in rev for ko in k['kous'] for m in ko['mokus'])),
                          'layer1_ordinary_account_ky': L1REC['total_revenue_thousand_yen']},
        'by_kan_vs_purpose': purpose_rows,
        'by_nature_reconstruction': nature_rows,
        'unmapped_setsu': unmapped,
    },
}
out['layer1_comparison']['revenue_total']['diff_ky'] = \
    out['layer1_comparison']['revenue_total']['layer2_collected_ky'] - L1REC['total_revenue_thousand_yen']

path = os.path.join(BASE, 'layer2', 'FY2024-layer2_kashiwa_validation.json')
with open(path, 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print('EXP moku mismatches:', len(exp_bad), '| kou diffs:', [r for r in exp_kou if r['diff']], '| kan diffs:', [r for r in exp_kan if r['diff']])
print('REV moku mismatches:', len(rev_bad), '| kou diffs:', [r for r in rev_kou if r['diff']], '| kan diffs:', [r for r in rev_kan if r['diff']])
print('coverage exp:', cov_exp)
print('coverage rev:', cov_rev)
print('total cmp:', out['layer1_comparison']['total'], out['layer1_comparison']['revenue_total'])
for r in purpose_rows: print('KAN', r)
for r in nature_rows: print('NATURE', r)
print('unmapped setsu:', unmapped)
print('wrote', path)
