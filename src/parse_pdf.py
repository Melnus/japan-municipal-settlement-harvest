# -*- coding: utf-8 -*-
"""Parser for the MIC unified-format 財政状況資料集 PDF (prefecture combined
files, 16 pages per municipality). Splits on 総括表 pages, then extracts by
label + first number on the line. Missing / '-' values stay null. By Melnus."""
import re, subprocess, sys, json

NUM = re.compile(r'-?\d[\d,]*(?:\.\d+)?')

def first_number_after(text, label):
    i = text.find(label)
    if i < 0: return None
    rest = text[i + len(label):]
    line = rest.split('\n')[0]
    m = NUM.search(line)
    if not m: return None
    tok = m.group(0)
    # a lone '-' is the no-value marker; NUM won't match a lone '-'
    return float(tok.replace(',', '')) if '.' in tok else int(tok.replace(',', ''))

def label_value_on_line(lines, label, start=0):
    """find first line containing label; return first number after label"""
    for ln in lines[start:]:
        if label in ln:
            seg = ln.split(label, 1)[1]
            if seg.startswith('比率'):  # 実質収支 vs 実質収支比率
                continue
            m = NUM.search(seg)
            if m:
                tok = m.group(0)
                return float(tok.replace(',', '')) if '.' in tok else int(tok.replace(',', ''))
            return None
    return None

SUMMARY_LABELS = {
    'total_revenue_thousand_yen': '歳入総額',
    'total_expenditure_thousand_yen': '歳出総額',
    'real_balance_thousand_yen': '実質収支',
    'standard_fiscal_scale_thousand_yen': '標準財政規模',
    'financial_capability_index': '財政力指数',
    'current_account_ratio': '経常収支比率',
    'real_debt_service_ratio': '実質公債費比率',
    'future_burden_ratio': '将来負担比率',
}
NATURE_LABELS = {
    'personnel_thousand_yen': '人件費',
    'assistance_thousand_yen': '扶助費',
    'public_debt_thousand_yen': '公債費',
    'goods_services_thousand_yen': '物件費',
    'maintenance_thousand_yen': '維持補修費',
    'subsidies_etc_thousand_yen': '補助費等',
    'transfers_out_thousand_yen': '繰出金',
    'reserve_funds_thousand_yen': '積立金',
    'investments_loans_thousand_yen': '投資・出資金・貸付金',
    'ordinary_construction_thousand_yen': '普通建設事業費',
    'disaster_recovery_thousand_yen': '災害復旧事業費',
    # Round-3: same dictionary additions as parse_xlsx.py (new schema keys).
    'unemployment_measures_thousand_yen': '失業対策事業費',
    'prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
}
PURPOSE_LABELS = {
    'assembly_thousand_yen': '議会費',
    'general_affairs_thousand_yen': '総務費',
    'welfare_thousand_yen': '民生費',
    'hygiene_thousand_yen': '衛生費',
    'labour_thousand_yen': '労働費',
    'agriculture_forestry_fisheries_thousand_yen': '農林水産業費',
    'commerce_industry_thousand_yen': '商工費',
    'civil_engineering_thousand_yen': '土木費',
    'fire_service_thousand_yen': '消防費',
    'education_thousand_yen': '教育費',
    'disaster_recovery_thousand_yen': '災害復旧費',
    'public_debt_thousand_yen': '公債費',
    'miscellaneous_thousand_yen': '諸支出金',
    # Round-3: same dictionary addition as parse_xlsx.py.
    'prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
}

def parse_block(pages):
    """pages: list of page texts for one municipality (page1=総括表, page2=(1))"""
    rec = {}
    p1 = pages[0]
    m = re.search(r'令和\s*(\d+)\s*年度\s*財政状況資料集', p1[:600])
    if not m:
        m = re.search(r'令和\s*(\d+)\s*年度', p1[:600])
    rec['declared_fiscal_year'] = (2018 + int(m.group(1))) if m else None
    lines1 = p1.splitlines()
    m = re.search(r'市町村名\s+(\S+)', p1)
    rec['area'] = m.group(1) if m else None
    m = re.search(r'都道府県名\s+(\S+)', p1)
    rec['prefecture'] = m.group(1) if m else None
    for key, label in SUMMARY_LABELS.items():
        rec[key] = label_value_on_line(lines1, label)
    rec['census_population'] = label_value_on_line(lines1, '令和2年国調(人)')
    # resident population: line with 令XX.01.01(人)
    resident = None; best_year = -1
    for ln in lines1:
        mm = re.search(r'令\s*(\d+)\.01\.01\(人\)', ln)
        if mm:
            seg = ln[mm.end():]
            nm = NUM.search(seg)
            if nm and int(mm.group(1)) > best_year:
                best_year = int(mm.group(1)); resident = int(nm.group(0).replace(',', ''))
    rec['resident_population'] = resident
    rec['total_area_km2'] = label_value_on_line(lines1, '面積 (k㎡)')
    rec['households'] = label_value_on_line(lines1, '世帯数 (世帯)')
    # page 2: purpose (before nature header) / nature (after nature header)
    nature = {k: None for k in NATURE_LABELS}
    purpose = {k: None for k in PURPOSE_LABELS}
    if len(pages) > 1:
        lines2 = pages[1].splitlines()
        hdr = None
        for i, ln in enumerate(lines2):
            if '性質別歳出の状況' in ln: hdr = i; break
        if hdr is not None:
            for key, label in PURPOSE_LABELS.items():
                purpose[key] = label_value_on_line(lines2[:hdr + 1], label)
            for key, label in NATURE_LABELS.items():
                nature[key] = label_value_on_line(lines2[hdr:], label)
    rec['expenditure_by_nature'] = nature
    rec['expenditure_by_purpose'] = purpose
    return rec

def parse_pdf(path):
    txt = subprocess.run(['pdftotext', '-layout', path, '-'], capture_output=True, text=True).stdout
    pages = txt.split('\f')
    blocks = []
    cur = None
    for p in pages:
        if '総括表（市町村）' in p:
            if cur: blocks.append(cur)
            cur = [p]
        elif cur is not None:
            cur.append(p)
    if cur: blocks.append(cur)
    return [parse_block(b) for b in blocks]

if __name__ == '__main__':
    for rec in parse_pdf(sys.argv[1]):
        print(json.dumps(rec, ensure_ascii=False))
