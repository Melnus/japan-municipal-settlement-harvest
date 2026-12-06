# -*- coding: utf-8 -*-
"""Harvester-style dictionary parser for the MIC unified-format
財政状況資料集 Excel (per-municipality .xlsx / .xls).
Label-driven: finds row labels in 総括表 / 普通会計の状況 sheets and takes the
first numeric cell to the right. Missing / '-' values stay null.
Also detects the fiscal year declared inside the file itself
(総括表 title: 令和X年度 財政状況資料集) so multi-year pages can be sorted
mechanically. By Melnus."""
import re, sys, json

def norm(s):
    if not isinstance(s, str): return s
    return re.sub(r'[\s　]+', '', s)

def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)

def grid_openpyxl(ws):
    g = {}
    for row in ws.iter_rows():
        for c in row:
            if c.value is not None and str(c.value).strip() != '':
                g[(c.row, c.column)] = c.value
    return g

def find_labels(g, label):
    """return list of (row,col) whose normalised text equals label"""
    out = []
    for (r, c), v in g.items():
        if isinstance(v, str) and norm(v) == label:
            out.append((r, c))
    return sorted(out)

def value_right(g, r, c, max_skip=40):
    for cc in range(c + 1, c + 1 + max_skip):
        v = g.get((r, cc))
        if v is None: continue
        if is_num(v): return v
        if isinstance(v, str) and v.strip() in ('-', '－', '―'): return None
        if isinstance(v, str) and v.strip() != '': continue
    return None

def text_right(g, r, c, max_skip=40):
    for cc in range(c + 1, c + 1 + max_skip):
        v = g.get((r, cc))
        if isinstance(v, str) and v.strip(): return v.strip()
    return None

SUMMARY_FIELDS = {
    'total_revenue_thousand_yen': '歳入総額',
    'total_expenditure_thousand_yen': '歳出総額',
    'real_balance_thousand_yen': '実質収支',
    'standard_fiscal_scale_thousand_yen': '標準財政規模',
    'financial_capability_index': '財政力指数',
    'current_account_ratio': '経常収支比率',
    'real_debt_service_ratio': '実質公債費比率',
    'future_burden_ratio': '将来負担比率',
}
NATURE_FIELDS = {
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
    # Round-3: rows present in some municipalities' 性質別歳出 but missing
    # from the round-1/2 dictionary (validation failures: 厚真町・士幌町・
    # 階上町 失業対策事業費, 須崎市 前年度繰上充用金). New schema keys.
    'unemployment_measures_thousand_yen': '失業対策事業費',
    'prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
}
PURPOSE_FIELDS = {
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
    # Round-3: see NATURE_FIELDS note (須崎市 前年度繰上充用金).
    'prior_year_carryover_charge_thousand_yen': '前年度繰上充用金',
}

YEAR_TITLE = re.compile(r'令和\s*(\d+)\s*年度.*財政状況資料集')
YEAR_ANY = re.compile(r'令和\s*(\d+)\s*年度')

def declared_year(gs):
    """Fiscal year declared in the 総括表 itself. Title cell wins; otherwise
    the topmost 令和X年度 mention (current-year column precedes prior-year)."""
    best = None
    for (r, c), v in gs.items():
        if isinstance(v, str):
            m = YEAR_TITLE.search(v)
            if m: return 2018 + int(m.group(1))
    for (r, c), v in sorted(gs.items()):
        if isinstance(v, str) and r <= 4:
            m = YEAR_ANY.search(v)
            if m:
                y = 2018 + int(m.group(1))
                if best is None or r < best[0]: best = (r, y)
    return best[1] if best else None

def extract(gs, gf):
    """gs: 総括表 grid, gf: 普通会計の状況 grid -> record dict"""
    rec = {}
    rec['declared_fiscal_year'] = declared_year(gs)
    for pos in find_labels(gs, '都道府県名'):
        rec['prefecture'] = text_right(gs, *pos); break
    for pos in find_labels(gs, '市町村名'):
        rec['area'] = text_right(gs, *pos); break
    for key, label in SUMMARY_FIELDS.items():
        val = None
        for pos in find_labels(gs, label):
            val = value_right(gs, *pos)
            if val is not None: break
        rec[key] = val
    census = None
    for (r, c), v in gs.items():
        if isinstance(v, str) and '国調(人)' in v and '令和' in v:
            val = value_right(gs, r, c)
            if val is not None: census = val
    rec['census_population'] = census
    best = None
    for (r, c), v in gs.items():
        if isinstance(v, str):
            m = re.search(r'令\s*(\d+)\.01\.01\(人\)', v)
            if m:
                val = value_right(gs, r, c)
                if val is not None and (best is None or int(m.group(1)) > best[0]):
                    best = (int(m.group(1)), val)
    rec['resident_population'] = best[1] if best else None
    rec['resident_population_reiwa_year'] = (best[0] + 2018) if best else None
    for key, label in (('total_area_km2', '面積(k㎡)'), ('households', '世帯数(世帯)')):
        val = None
        for (r, c), v in gs.items():
            if isinstance(v, str) and norm(v) == label:
                val = value_right(gs, r, c)
                if val is not None: break
        rec[key] = val
    def section_row(label):
        pos = find_labels(gf, label)
        return pos[0][0] if pos else None
    nature_row = section_row('性質別歳出の状況（単位千円・％）') or section_row('性質別歳出の状況')
    purpose_row = section_row('目的別歳出の状況（単位千円・％）') or section_row('目的別歳出の状況')
    max_row = max(r for r, c in gf) if gf else 0
    def scoped(label, lo, hi):
        for (r, c) in find_labels(gf, label):
            if lo <= r <= hi:
                return value_right(gf, r, c)
        return None
    nature = {}
    if nature_row:
        for key, label in NATURE_FIELDS.items():
            nature[key] = scoped(label, nature_row, max_row)
    rec['expenditure_by_nature'] = nature
    purpose = {}
    if purpose_row:
        hi = (nature_row - 1) if nature_row and nature_row > purpose_row else max_row
        for key, label in PURPOSE_FIELDS.items():
            purpose[key] = scoped(label, purpose_row, hi)
    rec['expenditure_by_purpose'] = purpose
    rev = None
    for pos in find_labels(gf, '歳入合計'):
        rev = value_right(gf, *pos)
        if rev is not None: break
    rec['revenue_total_check_thousand_yen'] = rev
    return rec

def pick_sheet(names, target):
    """Round-2: tolerate sheet-name variants seen in the wild:
    trailing spaces ('普通会計の状況 '), leading marks ('●総括表'),
    numbering ('(1)普通会計の状況'), suffixes ('普通会計の状況 (新)/(2)')."""
    def norm_name(s):
        return re.sub(r'[\s　●○]+', '', s)
    for n in names:
        if norm_name(n) == target:
            return n
    for n in names:
        nn = norm_name(n)
        if nn.endswith(target) and len(nn) - len(target) <= 4:
            return n
        # Round-3: allow the 差替 suffix variant ('普通会計の状況 差替',
        # 愛媛県砥部町FY2021). Exact match above still wins.
        if nn.startswith(target) and re.fullmatch(r'\(.+\)|差替', nn[len(target):]):
            return n
    return None

def _repaired_copy(path):
    """Round-2: some published workbooks reference an external link
    (externalReference rIdNN) whose relationship entry was stripped,
    which makes openpyxl raise KeyError('Unknown relationship').
    Cached sheet values are intact, so drop the dangling
    <externalReferences> block in a repaired copy and parse that."""
    import zipfile, io, os, tempfile
    zin = zipfile.ZipFile(path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == 'xl/workbook.xml':
                text = data.decode('utf-8', errors='ignore')
                text = re.sub(r'<externalReferences>.*?</externalReferences>', '', text, flags=re.S)
                data = text.encode('utf-8')
            zout.writestr(item, data)
    fd, tmp = tempfile.mkstemp(suffix='.xlsx')
    with os.fdopen(fd, 'wb') as f:
        f.write(buf.getvalue())
    return tmp

def parse_xlsx(path):
    import openpyxl, os
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    except KeyError as e:
        if 'Unknown relationship' not in str(e):
            raise
        tmp = _repaired_copy(path)
        try:
            wb = openpyxl.load_workbook(tmp, data_only=True, read_only=True)
            names = wb.sheetnames
            s_name = pick_sheet(names, '総括表')
            f_name = pick_sheet(names, '普通会計の状況')
            if s_name is None or f_name is None:
                raise ValueError(f'template sheets missing: {names[:4]}')
            gs = grid_openpyxl(wb[s_name])
            gf = grid_openpyxl(wb[f_name])
            wb.close()
            return extract(gs, gf)
        finally:
            os.unlink(tmp)
    names = wb.sheetnames
    s_name = pick_sheet(names, '総括表')
    f_name = pick_sheet(names, '普通会計の状況')
    if s_name is None or f_name is None:
        raise ValueError(f'template sheets missing: {names[:4]}')
    gs = grid_openpyxl(wb[s_name])
    gf = grid_openpyxl(wb[f_name])
    wb.close()
    return extract(gs, gf)

def parse_xls(path):
    try:
        import xlrd
    except ImportError:
        import os, sys
        vendor = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'vendor')
        if vendor not in sys.path:
            sys.path.insert(0, vendor)
        import xlrd
    wb = xlrd.open_workbook(path)
    names = wb.sheet_names()
    s_name = pick_sheet(names, '総括表')
    f_name = pick_sheet(names, '普通会計の状況')
    if s_name is None or f_name is None:
        raise ValueError(f'template sheets missing: {names[:4]}')
    def g_of(name):
        ws = wb.sheet_by_name(name)
        g = {}
        for r in range(ws.nrows):
            for c in range(ws.ncols):
                v = ws.cell_value(r, c)
                if v is not None and str(v).strip() != '':
                    g[(r + 1, c + 1)] = v
        return g
    return extract(g_of(s_name), g_of(f_name))

def parse_excel(path):
    if path.lower().endswith('.xls'):
        return parse_xls(path)
    return parse_xlsx(path)

if __name__ == '__main__':
    rec = parse_excel(sys.argv[1])
    print(json.dumps(rec, ensure_ascii=False, indent=1))
