# -*- coding: utf-8 -*-
"""Layer-2 adapter (pilot): Kashiwa City FY2024 settlement book
(歳入歳出決算書 + 歳入歳出決算事項別明細書).

Extracts the 款 (kan) / 項 (kou) / 目 (moku) / 節 (setsu) hierarchy with
amounts from the general-account (一般会計) detail tables of the statutory
settlement book PDF, using word coordinates (pdfplumber). Amounts are
transcribed as printed (yen); nothing is inferred or corrected. Rows that
cannot be parsed are logged, never fabricated. By Melnus.

Layout facts (verified on r6k_kessansho.pdf, landscape A4 841.9x595.3):
  expenditure detail: PDF pages 192-589, revenue detail: pages 64-191.
  Columns are identified by the right edge (x1) of numeric tokens:
    A budget-total (目): x1 <= 200
    B setsu budget:      245 < x1 <= 320
    C settled amount:    320 < x1 <= 398   (支出済額 / 調定額)
    D next column:       398 < x1 <= 475   (翌年度繰越額 / 収入済額)
    E next column:       475 < x1 <= 552   (不用額 / 不納欠損額)
    F revenue only:      550 < x1 <= 622   (収入未済額)
  Notes （備考） start at x0 >= 555 (exp) / 625 (rev) and are ignored.
  Long remarks overflow onto following pages where the 目 name is
  reprinted without amounts; such repeats are detected and skipped.
"""
import json, re, sys, os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'vendor'))
import pdfplumber

BASE = os.path.join(os.path.dirname(__file__), '..')
PDF = os.path.join(BASE, 'sources_layer2', 'kashiwa', 'r6k_kessansho.pdf')
OUT = os.path.join(BASE, 'layer2', 'FY2024-layer2_kashiwa.json')

NUM = re.compile(r'^-?[0-9]{1,3}(?:,[0-9]{3})*$|^-?[0-9]+$')

# Running-head lines (account name + page numbers only, e.g. "一般会計1一般会計2")
# carry no fiscal data and are not parse problems (Fix 4, 2026-12-07;
# same predicate as layer2_general.RUNNING_HEAD_PAT).
RUNNING_HEAD_PAT = re.compile(
    r"^\s*(?:一般会計|特別会計)(?:\s*\d+)?"
    r"(?:\s*(?:一般会計|特別会計)(?:\s*\d+)?)*\s*$")

def numval(tok):
    if tok is None: return None
    t = tok.replace(',', '').replace('△', '-')
    try: return int(t)
    except ValueError: return None

def is_num(tok):
    return bool(NUM.match(tok))

def lines_of(page):
    """cluster words into lines with a sliding 2.5pt window on `top`.
    Fixed buckets split header lines whose tokens straddle a boundary
    (e.g. '項' at top 52.6 vs '1 総務管理費' at 52.5).
    x_tolerance=1: with the default (3) the row number and the item name
    are sometimes merged into a single word (e.g. '1議会費')."""
    words = page.extract_words(use_text_flow=False, keep_blank_chars=False,
                               x_tolerance=1, y_tolerance=3)
    words.sort(key=lambda w: (w['top'], w['x0']))
    out, cur, base = [], [], None
    for w in words:
        if base is None or abs(w['top'] - base) <= 2.5:
            if base is None: base = w['top']
            cur.append(w)
        else:
            out.append(sorted(cur, key=lambda w: w['x0']))
            cur, base = [w], w['top']
    if cur: out.append(sorted(cur, key=lambda w: w['x0']))
    return out

HEADER_TOKENS = {'目', '節', '現', '額', '計', '区', '分', '金', '予', '算',
                 '支', '出', '済', '調', '定', '収', '入', '不', '用', '翌',
                 '年', '度', '繰', '越', '欠', '損', '未', '還', '付', '考',
                 '（単位：円）'}

def col_of(x1, kind):
    if x1 <= 200: return 'A'
    if 245 < x1 <= 320: return 'B'
    if 320 < x1 <= 398: return 'C'
    if 398 < x1 <= 475: return 'D'
    if kind == 'exp':
        if 475 < x1 <= 552: return 'E'
    else:
        if 475 < x1 <= 548: return 'E'
        if 550 < x1 <= 622: return 'F'
    return None

def parse_pages(pdf, page_range, kind):
    """kind: 'exp' or 'rev'. Returns (kans, totals, problems)."""
    kans = []
    cur_kan = cur_kou = cur_moku = cur_setsu = None
    kou_totals, kan_totals = {}, {}
    problems = []

    def amounts(ws, skip_first=False):
        am = {}
        for i, w in enumerate(ws):
            if skip_first and i == 0:
                continue  # the row-number token itself sits inside column A's x-range
            if is_num(w['text']):
                c = col_of(w['x1'], kind)
                if c: am[c] = numval(w['text'])
        return am

    for pno in page_range:
        page = pdf.pages[pno - 1]
        for ws in lines_of(page):
            top = ws[0]['top']
            if top >= 556:  # footer
                continue
            texts = [w['text'] for w in ws]
            # column-header / sub-header lines: no numerals -> skip unless name continuation
            has_num_token = any(is_num(t) for t in texts)
            # --- 款 header ---
            if texts and texts[0] == '款':
                nums = [w['text'] for w in ws if w['text'].isascii() and w['text'].isdigit()]
                name = ''.join(w['text'] for w in ws[1:] if w['x0'] < 300 and not (w['text'].isascii() and w['text'].isdigit()))
                if nums and name:
                    last = kans[-1] if kans else None
                    if last and last['no'] == int(nums[0]) and last['name'] == name:
                        cur_kan = last  # repeated header on a continuation page
                    else:
                        cur_kan = {'no': int(nums[0]), 'name': name, 'kous': []}
                        kans.append(cur_kan); cur_kou = cur_moku = cur_setsu = None
                continue
            # --- 項 header ---
            if texts and texts[0] == '項':
                nums = [w['text'] for w in ws if w['text'].isascii() and w['text'].isdigit()]
                name = ''.join(w['text'] for w in ws[1:] if w['x0'] < 300 and not (w['text'].isascii() and w['text'].isdigit()))
                if nums and name and cur_kan is not None:
                    # repeated header for the same 項 on a continuation page:
                    # keep the in-progress 目 so its 節 rows can continue
                    last = cur_kan['kous'][-1] if cur_kan['kous'] else None
                    if last and last['no'] == int(nums[0]) and last['name'] == name:
                        cur_kou = last
                    else:
                        cur_kou = {'no': int(nums[0]), 'name': name, 'mokus': []}
                        cur_kan['kous'].append(cur_kou)
                        cur_moku = cur_setsu = None
                continue
            # --- 合計 rows ---
            joined = ''.join(texts)
            if '項合計' in joined or '款合計' in joined:
                am = amounts(ws)
                tgt = kou_totals if '項合計' in joined else kan_totals
                key = (cur_kan['no'] if cur_kan else None,
                       cur_kou['no'] if (cur_kou and '項合計' in joined) else None)
                tgt[key] = {'page': pno, **am}
                continue
            if not amounts(ws):
                # No data-column numbers on this line: it is a header line, a
                # footer line, or a wrapped-name continuation. (Remarks-column
                # numbers do not map to data columns and must not block this.)
                if any(t.startswith('（歳') for t in texts):
                    continue  # page footer
                # table column-header lines consist only of header kanji
                if all(t in HEADER_TOKENS for t, w in zip(texts, ws) if w['x0'] < 555):
                    continue
                if any(t in HEADER_TOKENS for t in texts) and len(texts) <= 4:
                    continue
                name_moku = ''.join(t for t, w in zip(texts, ws) if 73 <= w['x0'] <= 132 and not is_num(t))
                name_setsu = ''.join(t for t, w in zip(texts, ws) if 203 <= w['x0'] <= 252 and not is_num(t))
                if name_setsu and cur_setsu is not None:
                    if not cur_setsu['name'].endswith(name_setsu):
                        cur_setsu['name'] += name_setsu
                    continue
                if name_moku and cur_moku is not None:
                    if not cur_moku['name'].endswith(name_moku):
                        cur_moku['name'] += name_moku
                    continue
                continue
            # --- data rows ---
            first = ws[0]
            if any(t.startswith('（歳') for t in texts):
                continue  # page footer （歳出）/（歳入） + 款 name
            # 節 row sharing a line with a reprinted 目 header: on continuation
            # pages the (merged) 目 cell is reprinted on the same line as the
            # first continuing 節 row. A 1-2 digit token at x0 185-210 with
            # x1 <= 215 is the 節 number; check for it before the 目 test.
            setsu_no_idx = None
            for i, w in enumerate(ws):
                if 185 <= w['x0'] <= 210 and w['x1'] <= 215 and \
                   w['text'].isascii() and w['text'].isdigit() and len(w['text']) <= 2:
                    setsu_no_idx = i
                    break
            if setsu_no_idx is not None:
                name = ''.join(w['text'] for w in ws if 203 <= w['x0'] <= 252 and not is_num(w['text']))
                am = {}
                for w in ws:
                    if w['x0'] < 180: continue  # reprinted 目 number/name zone
                    if is_num(w['text']):
                        c = col_of(w['x1'], kind)
                        if c: am[c] = numval(w['text'])
                if cur_moku is None:
                    problems.append({'page': pno, 'issue': 'setsu without moku', 'text': joined[:40]})
                    continue
                cur_setsu = {'no': int(ws[setsu_no_idx]['text']), 'name': name, 'page': pno,
                             'budget_yen': am.get('B'),
                             'settled_yen': am.get('C'),
                             'col_d_yen': am.get('D'), 'col_e_yen': am.get('E'),
                             'col_f_yen': am.get('F')}
                cur_moku['setsus'].append(cur_setsu)
                continue
            # 目 row: leading number at x0 60-73
            if first['x0'] <= 73 and is_num(first['text']):
                name = ''.join(w['text'] for w in ws if 73 <= w['x0'] <= 132 and not is_num(w['text']))
                am = amounts(ws, skip_first=True)
                no = int(first['text'])
                if cur_moku is not None and cur_kou is not None and \
                   cur_moku['no'] == no and not am:
                    continue  # reprinted 目 header (no amounts) on an overflow page
                if cur_kou is None:
                    problems.append({'page': pno, 'issue': 'moku without kou', 'text': joined[:40]})
                    continue
                cur_moku = {'no': no, 'name': name, 'page': pno,
                            'budget_yen': am.get('A'),
                            'settled_yen': am.get('C'),
                            'col_d_yen': am.get('D'), 'col_e_yen': am.get('E'),
                            'col_f_yen': am.get('F'),
                            'amounts_seen': bool(am), 'setsus': []}
                cur_kou['mokus'].append(cur_moku); cur_setsu = None
                continue
            # 節 row: leading number at x0 188-207 (2-digit numbers start at 192.8,
            # 1-digit at 197; both right-aligned in the same cell)
            if 188 <= first['x0'] <= 207 and is_num(first['text']):
                name = ''.join(w['text'] for w in ws if 203 <= w['x0'] <= 252 and not is_num(w['text']))
                am = amounts(ws, skip_first=True)
                if cur_moku is None:
                    problems.append({'page': pno, 'issue': 'setsu without moku', 'text': joined[:40]})
                    continue
                cur_setsu = {'no': int(first['text']), 'name': name, 'page': pno,
                             'budget_yen': am.get('B'),
                             'settled_yen': am.get('C'),
                             'col_d_yen': am.get('D'), 'col_e_yen': am.get('E'),
                             'col_f_yen': am.get('F')}
                cur_moku['setsus'].append(cur_setsu)
                continue
            # A 節 name may wrap onto a line that also carries the carryover
            # breakdown (繰越明許費/事故繰越 amounts in column D only), e.g.
            # '購入費  26,726,000'. Append the name fragment; amounts of such
            # breakdown lines are NOT added anywhere (the row total is on the
            # first line), and the line is not counted as a problem.
            frag = ''.join(t for t, w in zip(texts, ws) if 203 <= w['x0'] <= 252 and not is_num(t))
            cols_used = {col_of(w['x1'], kind) for t, w in zip(texts, ws) if is_num(t)}
            cols_used.discard(None)
            if frag and cur_setsu is not None and cols_used and cols_used <= {'D'}:
                if not cur_setsu['name'].endswith(frag):
                    cur_setsu['name'] += frag
                continue
            # numeric line that fits neither row type
            if any(is_num(t) and col_of(w['x1'], kind) for t, w in zip(texts, ws)):
                if not RUNNING_HEAD_PAT.match(joined):
                    problems.append({'page': pno, 'issue': 'unclassified numeric line',
                                     'text': joined[:60]})
    return kans, kou_totals, kan_totals, problems

def main():
    with pdfplumber.open(PDF) as pdf:
        exp_kans, exp_kou_tot, exp_kan_tot, exp_prob = parse_pages(pdf, range(192, 590), 'exp')
        rev_kans, rev_kou_tot, rev_kan_tot, rev_prob = parse_pages(pdf, range(64, 192), 'rev')

    def shape(kans, kind):
        out = []
        for kan in kans:
            k = {'no': kan['no'], 'name': kan['name'], 'kous': []}
            for kou in kan['kous']:
                kk = {'no': kou['no'], 'name': kou['name'], 'mokus': []}
                for m in kou['mokus']:
                    mm = {'no': m['no'], 'name': m['name'], 'page': m['page'],
                          'budget_yen': m['budget_yen']}
                    if kind == 'exp':
                        mm.update({'spent_yen': m['settled_yen'],
                                   'carryover_yen': m['col_d_yen'],
                                   'unused_yen': m['col_e_yen']})
                    else:
                        mm.update({'assessed_yen': m['settled_yen'],
                                   'collected_yen': m['col_d_yen'],
                                   'written_off_yen': m['col_e_yen'],
                                   'outstanding_yen': m['col_f_yen']})
                    ss = []
                    for s in m['setsus']:
                        srec = {'no': s['no'], 'name': s['name'], 'page': s['page'],
                                'budget_yen': s['budget_yen']}
                        if kind == 'exp':
                            srec.update({'spent_yen': s['settled_yen'],
                                         'carryover_yen': s['col_d_yen'],
                                         'unused_yen': s['col_e_yen']})
                        else:
                            srec.update({'assessed_yen': s['settled_yen'],
                                         'collected_yen': s['col_d_yen'],
                                         'written_off_yen': s['col_e_yen'],
                                         'outstanding_yen': s['col_f_yen']})
                        ss.append(srec)
                    mm['setsus'] = ss
                    kk['mokus'].append(mm)
                k['kous'].append(kk)
            out.append(k)
        return out

    rec = {
        'municipality': '柏市', 'municipality_code': '122173',
        'prefecture': '千葉県', 'fiscal_year': 2024,
        'account': '一般会計', 'unit': 'yen',
        'source': {
            'document': '令和6年度柏市歳入歳出決算書（歳入歳出決算事項別明細書）',
            'url': 'https://www.city.kashiwa.lg.jp/documents/3534/6kessannsyo.pdf',
            'file': 'sources_layer2/kashiwa/r6k_kessansho.pdf',
            'expenditure_pages_pdf': [192, 589], 'revenue_pages_pdf': [64, 191],
            'extraction_method': 'pdfplumber word coordinates; columns by numeric-token right edge',
        },
        'expenditure': shape(exp_kans, 'exp'),
        'revenue': shape(rev_kans, 'rev'),
        'printed_totals': {
            'expenditure_kou': {f'{k[0]}-{k[1]}': v for k, v in exp_kou_tot.items()},
            'expenditure_kan': {f'{k[0]}': v for k, v in exp_kan_tot.items()},
            'revenue_kou': {f'{k[0]}-{k[1]}': v for k, v in rev_kou_tot.items()},
            'revenue_kan': {f'{k[0]}': v for k, v in rev_kan_tot.items()},
        },
        'parse_problems': {'expenditure': exp_prob, 'revenue': rev_prob},
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    # quick summary
    def tot(kans):
        s = sum((m['settled_yen'] or 0) for k in kans for ko in k['kous'] for m in ko['mokus'])
        ss = sum((x['settled_yen'] or 0) for k in kans for ko in k['kous'] for m in ko['mokus'] for x in m['setsus'])
        nm = sum(1 for k in kans for ko in k['kous'] for m in ko['mokus'])
        ns = sum(1 for k in kans for ko in k['kous'] for m in ko['mokus'] for x in m['setsus'])
        return s, ss, nm, ns
    es, ess, em, esn = tot(exp_kans)
    rs, rss, rm, rsn = tot(rev_kans)
    print(f'EXP moku total settled: {es:,}  setsu total: {ess:,}  moku={em} setsu={esn} problems={len(exp_prob)}')
    print(f'REV moku total assessed: {rs:,}  setsu total: {rss:,}  moku={rm} setsu={rsn} problems={len(rev_prob)}')
    print('wrote', OUT)

if __name__ == '__main__':
    main()
