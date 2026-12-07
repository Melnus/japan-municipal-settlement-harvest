# -*- coding: utf-8 -*-
"""Round-1 full run: mechanically harvest the MIC unified-format
財政状況資料集 for all 47 prefectures, FY2020-FY2024.

Design (per the round-1 instruction):
- Start from the MIC per-year index (r02..r06). Prefecture pages are crawled
  once (deduplicated by URL across years); files found there are downloaded
  once, parsed once, and assigned to the fiscal year DECLARED INSIDE each
  file (総括表 title), so multi-year pages sort themselves out.
- Designated cities come from the MIC-hosted Excel files on the index.
- The MIC overview ZIPs are used ONLY as a roster (filenames carry the
  6-digit municipality code + official name) for code join and for naming
  missing municipalities in the count check.
- No per-municipality manual fixes. Anything failing download / parse /
  validation is registered in exceptions.json for round 2.
Politeness: per host at most 1 concurrent connection, with >=1.1s between
request starts to the same host; parallelism (max 4 workers) happens only
across different hosts; retries <= 2.
By Melnus."""
import json, os, re, sys, time, hashlib, zipfile, io
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, unquote

import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(BASE, 'state')
RAW = os.path.join(BASE, 'raw_full')
os.makedirs(STATE, exist_ok=True)
os.makedirs(RAW, exist_ok=True)
sys.path.insert(0, os.path.join(BASE, 'src'))
from parse_xlsx import parse_excel
from parse_pdf import parse_pdf

UA = {'User-Agent': 'Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)'}
TIMEOUT = 90
MAX_BYTES = 80 * 1024 * 1024

PREFS = ['北海道','青森県','岩手県','宮城県','秋田県','山形県','福島県','茨城県','栃木県','群馬県',
'埼玉県','千葉県','東京都','神奈川県','新潟県','富山県','石川県','福井県','山梨県','長野県',
'岐阜県','静岡県','愛知県','三重県','滋賀県','京都府','大阪府','兵庫県','奈良県','和歌山県',
'鳥取県','島根県','岡山県','広島県','山口県','徳島県','香川県','愛媛県','高知県','福岡県',
'佐賀県','長崎県','熊本県','大分県','宮崎県','鹿児島県','沖縄県']
SLUG = {'北海道':'hokkaido','青森県':'aomori','岩手県':'iwate','宮城県':'miyagi','秋田県':'akita',
'山形県':'yamagata','福島県':'fukushima','茨城県':'ibaraki','栃木県':'tochigi','群馬県':'gunma',
'埼玉県':'saitama','千葉県':'chiba','東京都':'tokyo','神奈川県':'kanagawa','新潟県':'niigata',
'富山県':'toyama','石川県':'ishikawa','福井県':'fukui','山梨県':'yamanashi','長野県':'nagano',
'岐阜県':'gifu','静岡県':'shizuoka','愛知県':'aichi','三重県':'mie','滋賀県':'shiga',
'京都府':'kyoto','大阪府':'osaka','兵庫県':'hyogo','奈良県':'nara','和歌山県':'wakayama',
'鳥取県':'tottori','島根県':'shimane','岡山県':'okayama','広島県':'hiroshima','山口県':'yamaguchi',
'徳島県':'tokushima','香川県':'kagawa','愛媛県':'ehime','高知県':'kochi','福岡県':'fukuoka',
'佐賀県':'saga','長崎県':'nagasaki','熊本県':'kumamoto','大分県':'oita','宮崎県':'miyazaki',
'鹿児島県':'kagoshima','沖縄県':'okinawa'}
DESIGNATED = {'札幌市':'北海道','仙台市':'宮城県','さいたま市':'埼玉県','千葉市':'千葉県',
'横浜市':'神奈川県','川崎市':'神奈川県','相模原市':'神奈川県','新潟市':'新潟県',
'静岡市':'静岡県','浜松市':'静岡県','名古屋市':'愛知県','京都市':'京都府','大阪市':'大阪府',
'堺市':'大阪府','神戸市':'兵庫県','岡山市':'岡山県','広島市':'広島県','北九州市':'福岡県',
'福岡市':'福岡県','熊本市':'熊本県'}
YEARS = [2020, 2021, 2022, 2023, 2024]

def load_state(name, default):
    p = os.path.join(STATE, name)
    if os.path.exists(p):
        return json.load(open(p))
    return default

def save_state(name, obj):
    p = os.path.join(STATE, name)
    tmp = p + '.tmp'
    json.dump(obj, open(tmp, 'w'), ensure_ascii=False)
    os.replace(tmp, p)

def decode(content):
    for enc in ('utf-8', 'shift_jis', 'euc_jp'):
        try: return content.decode(enc)
        except Exception: pass
    return content.decode('utf-8', errors='ignore')

class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self.cur = None; self.txt = []
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            d = dict(attrs); self.cur = d.get('href'); self.txt = []
    def handle_data(self, data):
        if self.cur is not None: self.txt.append(data)
    def handle_endtag(self, tag):
        if tag == 'a' and self.cur is not None:
            self.links.append((self.cur, ''.join(self.txt).strip())); self.cur = None

class _FreshConnection:
    """One fresh connection per request. NOTE: reusing keep-alive sessions
    through this environment's egress proxy wedges workers (observed in
    round-1 runs B-F: all workers stuck in poll on stale pooled connections,
    CLOSE-WAIT accumulation). Plain per-request connections (run A) never
    wedged, so we pay the handshake cost instead."""
    max_redirects = 8
    @staticmethod
    def get(url, timeout=None, stream=False):
        return requests.get(url, headers=UA, timeout=timeout, stream=stream)

def session():
    return _FreshConnection
    return s

# ---- per-host politeness gate (user instruction, 2026-12-05) ----
# Same-host requests: at most 1 concurrent connection, and request starts
# spaced at least MIN_HOST_INTERVAL seconds apart (<= 1 request/sec/host).
# Different hosts may still proceed in parallel via the global worker pool.
import threading as _threading
MIN_HOST_INTERVAL = 1.1
_host_gates = {}
_host_gates_lock = _threading.Lock()

def _host_gate(host):
    with _host_gates_lock:
        g = _host_gates.get(host)
        if g is None:
            g = {'sem': _threading.Semaphore(1), 'mutex': _threading.Lock(), 'last': [0.0]}
            _host_gates[host] = g
        return g

def _get_once(url, binary):
    """One single HTTP attempt, executed under the per-host gate."""
    host = urlparse(url).netloc
    gate = _host_gate(host)
    gate['sem'].acquire()
    try:
        with gate['mutex']:
            wait = gate['last'][0] + MIN_HOST_INTERVAL - time.time()
            if wait > 0: time.sleep(wait)
            gate['last'][0] = time.time()
        if binary:
            with session().get(url, timeout=(10, 60), stream=True) as r:
                if r.status_code != 200:
                    return None, f'HTTP {r.status_code}', r.status_code in (404, 410, 403)
                chunks, total, t0 = [], 0, time.time()
                for chunk in r.iter_content(65536):
                    chunks.append(chunk); total += len(chunk)
                    if total > MAX_BYTES: return None, 'too_large', True
                    if time.time() - t0 > 150: return None, 'deadline_exceeded', True
                return b''.join(chunks), None, False
        r = session().get(url, timeout=(10, 60))
        if r.status_code == 200:
            return r.content, None, False
        return None, f'HTTP {r.status_code}', r.status_code in (404, 410, 403)
    finally:
        gate['sem'].release()

def fetch(url, binary=False):
    """GET with <=2 retries. Returns (status, content_bytes_or_None, error_or_None).
    All attempts pass through the per-host politeness gate (1 concurrent,
    >=1.1s between request starts to the same host)."""
    last = None
    for attempt in range(2):
        try:
            content, err, fatal = _get_once(url, binary)
            if content is not None:
                return 200, content, None
            last = err
            if fatal: break
        except requests.TooManyRedirects:
            return None, None, 'redirect_loop'
        except Exception as e:
            last = repr(e)[:200]
        time.sleep(1.0 * (attempt + 1))
    return None, None, last

# ---------------- MIC index ----------------

def parse_mic_index(year):
    reiwa = year - 2018
    url = f'https://www.soumu.go.jp/iken/zaisei/jyoukyou_shiryou/r{reiwa:02d}/index.html'
    content = None; err = None
    for attempt in range(5):
        status, content, err = fetch(url)
        if content is not None: break
        time.sleep(5 * (attempt + 1))
    if content is None: raise RuntimeError(f'MIC index r{reiwa:02d}: {err}')
    html = decode(content)
    out = {'index_url': url, 'pref_pages': {}, 'pref_zips': {}, 'designated': {}}
    # split into td cells; classify anchors inside each cell
    for td in re.findall(r'<td[^>]*>(.*?)</td>', html, re.S):
        anchors = re.findall(r'href="([^"]+)"[^>]*>(.*?)</a>', td, re.S)
        anchors = [(urljoin(url, h), re.sub(r'<[^>]+>', '', t).strip()) for h, t in anchors]
        for h, t in anchors:
            name = t.lstrip('■').strip()
            if name in PREFS:
                if h.startswith('https://www.soumu.go.jp') and (h.endswith('.xlsx') or h.endswith('.xls')):
                    continue  # prefecture's own file, not the municipal page
                out['pref_pages'][name] = h
                for h2, t2 in anchors:
                    if h2.endswith('.zip'): out['pref_zips'][name] = h2
            elif name in DESIGNATED and (h.endswith('.xlsx') or h.endswith('.xls')):
                out['designated'][name] = h
    return out

# ---------------- roster from overview ZIP ----------------

def build_roster(year, pref, zip_url, roster):
    # NOTE: MIC overview ZIPs exclude designated cities by design (the index's
    # municipal section is 政令指定都市を除く). Filename codes are the official
    # 6-digit codes with leading zeros dropped in some prefectures (5-6 chars).
    existing = roster.get(str(year), {}).get(pref)
    if existing: return
    status, content, err = fetch(zip_url, binary=True)
    entry = []
    if content is not None:
        zdir = os.path.join(RAW, '_mic_zips', str(year))
        os.makedirs(zdir, exist_ok=True)
        with open(os.path.join(zdir, SLUG[pref] + '.zip'), 'wb') as f: f.write(content)
        try:
            z = zipfile.ZipFile(io.BytesIO(content))
            for n in z.namelist():
                # MIC ZIP member names are Shift_JIS; zipfile decodes them as
                # cp437, so recover the original bytes and decode as cp932.
                try:
                    n = n.encode('cp437').decode('cp932')
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
                base = n.rsplit('/', 1)[-1]
                m = re.match(r'(\d{5,6})_(.+)\.pdf$', base)
                if m: entry.append({'code': m.group(1).zfill(6), 'name': m.group(2)})
                elif base.lower().endswith('.pdf'):
                    entry.append({'code': None, 'name': re.sub(r'\.pdf$', '', base, flags=re.I)})
        except Exception as e:
            entry = []
            roster.setdefault('_errors', []).append({'year': year, 'prefecture': pref, 'error': repr(e)[:150]})
    else:
        roster.setdefault('_errors', []).append({'year': year, 'prefecture': pref, 'error': err})
    roster.setdefault(str(year), {})[pref] = entry

# ---------------- prefecture page crawl ----------------

FILE_EXTS = ('.xlsx', '.xls', '.pdf', '.zip')
SUBPAGE_HINT = re.compile(r'財政|資料集|令和|年度|市町村|zaisei|joukyou|shiryou|kessan', re.I)
MIXED_HINT = re.compile(r'財政状況|資料集|shiryou|joukyou|zaisei|kessan|決算|20(19|2[0-5])|r0[2-6]|令和', re.I)

def crawl_page(url, expected):
    """Return dict with file links [{url,text}], subpages followed, skipped count."""
    status, content, err = fetch(url)
    if content is None:
        return {'error': err, 'files': []}
    html = decode(content)
    p = LinkParser(); p.feed(html)
    files, subpages = [], []
    seen = set()
    for href, text in p.links:
        full = urljoin(url, href)
        low = full.lower().split('?')[0].split('#')[0]
        if any(low.endswith(e) for e in FILE_EXTS):
            if full not in seen:
                seen.add(full); files.append({'url': full, 'text': text[:80]})
    # index-type: follow one hop
    if len(files) == 0:
        cands = []
        for href, text in p.links:
            full = urljoin(url, href)
            if urlparse(full).netloc != urlparse(url).netloc: continue
            low = full.lower()
            if any(low.split('?')[0].endswith(e) for e in FILE_EXTS): continue
            if full == url: continue
            if SUBPAGE_HINT.search(text) or SUBPAGE_HINT.search(full):
                if full not in cands: cands.append(full)
        for sub in cands[:40]:
            subpages.append(sub)
            st2, c2, e2 = fetch(sub)
            if c2 is None: continue
            h2 = decode(c2)
            p2 = LinkParser(); p2.feed(h2)
            for href, text in p2.links:
                full = urljoin(sub, href)
                low = full.lower().split('?')[0].split('#')[0]
                if any(low.endswith(e) for e in FILE_EXTS) and full not in seen:
                    seen.add(full); files.append({'url': full, 'text': text[:80]})
            time.sleep(0.2)
    skipped = 0
    if expected and len(files) > expected * 2:
        kept = []
        for f in files:
            if MIXED_HINT.search(f['url']) or MIXED_HINT.search(f['text'] or ''):
                kept.append(f)
            else: skipped += 1
        files = kept[:600]
    return {'files': files, 'subpages_followed': subpages, 'skipped_mixed_files': skipped}

# ---------------- download & parse ----------------

def local_path_for(url, pref):
    h = hashlib.md5(url.encode()).hexdigest()[:12]
    base = unquote(urlparse(url).path.rsplit('/', 1)[-1]) or 'file'
    base = re.sub(r'[^\w.\-]', '_', base)[:80]
    d = os.path.join(RAW, SLUG.get(pref, 'misc'))
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f'{h}_{base}')

def download_one(item):
    url, pref = item['url'], item['pref']
    path = local_path_for(url, pref)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return url, {'path': path, 'status': 'ok', 'pref_hint': pref, 'cached': True}
    status, content, err = fetch(url, binary=True)
    if content is None:
        return url, {'path': None, 'status': 'error', 'error': err, 'pref_hint': pref}
    if len(content) > MAX_BYTES:
        return url, {'path': None, 'status': 'error', 'error': 'too_large', 'pref_hint': pref}
    with open(path, 'wb') as f: f.write(content)
    return url, {'path': path, 'status': 'ok', 'pref_hint': pref, 'size': len(content)}

def parse_one(item):
    url, dinfo = item
    path = dinfo['path']
    low = path.lower()
    try:
        if low.endswith('.zip'):
            recs = []
            z = zipfile.ZipFile(path)
            outdir = path + '_unzipped'
            os.makedirs(outdir, exist_ok=True)
            for n in z.namelist():
                base = n.rsplit('/', 1)[-1]
                if not any(base.lower().endswith(e) for e in ('.xlsx', '.xls', '.pdf')): continue
                target = os.path.join(outdir, re.sub(r'[^\w.\-]', '_', base)[:80])
                if not os.path.exists(target):
                    with open(target, 'wb') as f: f.write(z.read(n))
                sub_url = url + '#' + base
                try:
                    sub = parse_file(target)
                    for r in sub:
                        r['_source_url'] = sub_url; r['_source_name'] = base
                    recs.extend(sub)
                except Exception as e:
                    recs.append({'_parse_error': repr(e)[:200], '_source_url': sub_url, '_source_name': base})
            return url, {'records': recs, 'pref_hint': dinfo.get('pref_hint')}
        recs = parse_file(path)
        base = os.path.basename(path)
        for r in recs:
            r['_source_url'] = url; r['_source_name'] = base
        return url, {'records': recs, 'pref_hint': dinfo.get('pref_hint')}
    except Exception as e:
        return url, {'error': repr(e)[:250], 'pref_hint': dinfo.get('pref_hint')}

def parse_file(path):
    low = path.lower()
    if low.endswith(('.xlsx', '.xls')):
        return [parse_excel(path)]
    if low.endswith('.pdf'):
        return parse_pdf(path)
    raise ValueError('unsupported extension')

# ---------------- validation & finalize ----------------

def validate(rec, method):
    tot = rec.get('total_expenditure_thousand_yen')
    def sum_ok(d):
        if tot is None or not d: return None
        vals = [v for v in d.values() if v is not None]
        if not vals: return None
        return abs(sum(vals) - tot) < 0.5
    v = {
        'purpose_sum_ok': sum_ok(rec.get('expenditure_by_purpose')),
        'nature_sum_ok': sum_ok(rec.get('expenditure_by_nature')),
        'revenue_total_ok': None,
        'required_fields_ok': all(rec.get(k) is not None for k in
            ('total_revenue_thousand_yen', 'total_expenditure_thousand_yen')) and
            (rec.get('resident_population') is not None or rec.get('census_population') is not None),
    }
    if method in ('excel_template', 'xls_template'):
        rt = rec.get('revenue_total_check_thousand_yen')
        tr = rec.get('total_revenue_thousand_yen')
        v['revenue_total_ok'] = (abs(rt - tr) < 0.5) if (rt is not None and tr is not None) else None
    return v

def norm_name(s):
    return re.sub(r'[\s　]+', '', s or '')

def finalize(state):
    pages, downloads, parsed, roster = state['pages'], state['downloads'], state['parsed'], state['roster']
    sm = json.load(open(os.path.join(BASE, 'source_map.json')))
    expected = {p['prefecture']: p['municipality_count'] for p in sm['prefectures']}
    pool = {}   # (pref, area, year) -> (priority, record, method)
    exceptions = []
    route_conflicts = []
    year_unknown = {}
    for url, pr in parsed.items():
        if 'error' in pr: continue
        for r in pr.get('records', []):
            if '_parse_error' in r:
                exceptions.append({'category': '様式差異', 'prefecture': pr.get('pref_hint'),
                    'fiscal_year': None, 'area': None,
                    'detail': f"parse failed inside archive member: {r['_parse_error']}",
                    'source_url': r.get('_source_url')})
                continue
            year = r.get('declared_fiscal_year')
            pref = r.get('prefecture') or pr.get('pref_hint')
            area = r.get('area')
            if year is None or area is None or pref is None:
                key = pr.get('pref_hint') or pref or '不明'
                year_unknown[key] = year_unknown.get(key, 0) + 1
                continue
            if year not in YEARS: continue
            # round-2 fix: judge by the actual file name too, so zip members
            # and extension-less URLs (Tokyo) are not misread as PDF.
            _src = (r.get('_source_name') or '').lower()
            _url = r['_source_url'].lower().split('#')[0]
            method = ('excel_template' if (_src.endswith(('.xlsx', '.xlsb')) or _url.endswith(('.xlsx', '.xlsb')))
                      else 'xls_template' if (_src.endswith('.xls') or _url.endswith('.xls'))
                      else 'pdf_text_layer')
            prio = {'excel_template': 3, 'xls_template': 2, 'pdf_text_layer': 1}[method]
            k = (pref, area, year)
            rec = {kk: vv for kk, vv in r.items() if not kk.startswith('_')}
            rec['source'] = r.get('_source_name'); rec['source_url'] = r.get('_source_url')
            rec['extraction_method'] = method
            if k in pool:
                old_prio, old_rec, _ = pool[k]
                if prio > old_prio:
                    pool[k] = (prio, rec, method)
                elif prio == old_prio and old_rec.get('total_revenue_thousand_yen') != rec.get('total_revenue_thousand_yen'):
                    route_conflicts.append({'category': '経路重複・値不一致', 'prefecture': pref,
                        'fiscal_year': year, 'area': area,
                        'detail': f"kept {old_rec.get('total_revenue_thousand_yen')} vs duplicate {rec.get('total_revenue_thousand_yen')}",
                        'source_url': rec['source_url']})
                continue
            pool[k] = (prio, rec, method)
    for pref_hint, n in sorted(year_unknown.items()):
        exceptions.append({'category': '様式差異', 'prefecture': pref_hint, 'fiscal_year': None,
            'area': None, 'detail': f'{n} record(s) parsed but fiscal year / area not determinable from file content',
            'source_url': None})
    exceptions.extend(route_conflicts)
    # roster lookup
    def code_for(pref, year, area):
        for e in roster.get(str(year), {}).get(pref, []):
            if norm_name(e['name']) == norm_name(area): return e['code']
        for e in roster.get(str(year), {}).get(pref, []):
            if norm_name(e['name']).startswith(norm_name(area)) or norm_name(area).startswith(norm_name(e['name'])):
                return e['code']
        return None
    # assemble records
    by_py = {}
    for (pref, area, year), (prio, rec, method) in pool.items():
        rec['fiscal_year'] = year
        rec.pop('declared_fiscal_year', None)
        rec['municipality_code'] = code_for(pref, year, area)
        rec['validation'] = validate(rec, method)
        by_py.setdefault((pref, year), []).append(rec)
    # validation exceptions
    for (pref, year), recs in sorted(by_py.items()):
        for rec in recs:
            v = rec['validation']
            bad = [k for k in ('purpose_sum_ok', 'nature_sum_ok', 'revenue_total_ok') if v.get(k) is False]
            if bad:
                det = []
                if 'purpose_sum_ok' in bad:
                    s = sum(x for x in rec['expenditure_by_purpose'].values() if x is not None)
                    det.append(f"目的別合計 {s} != 歳出総額 {rec['total_expenditure_thousand_yen']} (diff {s - rec['total_expenditure_thousand_yen']})")
                if 'nature_sum_ok' in bad:
                    s = sum(x for x in rec['expenditure_by_nature'].values() if x is not None)
                    det.append(f"性質別合計 {s} != 歳出総額 {rec['total_expenditure_thousand_yen']} (diff {s - rec['total_expenditure_thousand_yen']})")
                if 'revenue_total_ok' in bad:
                    det.append(f"普通会計歳入合計 {rec.get('revenue_total_check_thousand_yen')} != 歳入総額 {rec.get('total_revenue_thousand_yen')}")
                exceptions.append({'category': '検算不一致', 'prefecture': pref, 'fiscal_year': year,
                    'area': rec['area'], 'detail': '; '.join(det), 'source_url': rec['source_url']})
            if not v['required_fields_ok']:
                miss = [k for k in ('total_revenue_thousand_yen', 'total_expenditure_thousand_yen') if rec.get(k) is None]
                if rec.get('resident_population') is None and rec.get('census_population') is None: miss.append('population')
                exceptions.append({'category': '必須欠落', 'prefecture': pref, 'fiscal_year': year,
                    'area': rec['area'], 'detail': f"missing: {', '.join(miss)}", 'source_url': rec['source_url']})
    # download / parse failure aggregation
    dl_agg = {}
    for url, d in downloads.items():
        if d.get('status') == 'error':
            key = (d.get('pref_hint'), d.get('error'))
            a = dl_agg.setdefault(key, {'count': 0, 'samples': []})
            a['count'] += 1
            if len(a['samples']) < 5: a['samples'].append(url)
    for (pref, err), a in sorted(dl_agg.items(), key=lambda x: str(x[0])):
        exceptions.append({'category': '取得不可', 'prefecture': pref, 'fiscal_year': None, 'area': None,
            'detail': f"{a['count']} file(s) failed to download: {err}", 'source_url': None,
            'sample_urls': a['samples']})
    parse_agg = {}
    for url, pr in parsed.items():
        if 'error' in pr:
            key = (pr.get('pref_hint'), pr['error'][:80])
            a = parse_agg.setdefault(key, {'count': 0, 'samples': []})
            a['count'] += 1
            if len(a['samples']) < 5: a['samples'].append(url)
    for (pref, err), a in sorted(parse_agg.items(), key=lambda x: str(x[0])):
        exceptions.append({'category': '様式差異', 'prefecture': pref, 'fiscal_year': None, 'area': None,
            'detail': f"{a['count']} file(s) downloaded but not parseable as the unified template: {err}",
            'source_url': None, 'sample_urls': a['samples']})
    # count check per pref x year
    index = {'generated_for': 'round1+round2+round3 merged FY2020-FY2024', 'years': {}}
    for year in YEARS:
        yinfo = {'expected_total': sum(expected.values()), 'records_total': 0, 'prefectures': {}}
        for pref in PREFS:
            recs = by_py.get((pref, year), [])
            exp = expected.get(pref, 0)
            yinfo['records_total'] += len(recs)
            pinfo = {'expected': exp, 'records': len(recs),
                'purpose_ok': sum(1 for r in recs if r['validation']['purpose_sum_ok']),
                'nature_ok': sum(1 for r in recs if r['validation']['nature_sum_ok']),
                'revenue_ok': sum(1 for r in recs if r['validation']['revenue_total_ok']),
                'required_ok': sum(1 for r in recs if r['validation']['required_fields_ok']),
                'all_checks_ok': sum(1 for r in recs if r['validation']['purpose_sum_ok'] and r['validation']['nature_sum_ok']
                                     and r['validation']['revenue_total_ok'] in (True, None) and r['validation']['required_fields_ok'])}
            if recs: pinfo['file'] = f'data/FY{year}-settlement_{SLUG[pref]}.json'
            yinfo['prefectures'][pref] = pinfo
            if len(recs) < exp:
                have = {norm_name(r['area']) for r in recs}
                missing = [e['name'] for e in roster.get(str(year), {}).get(pref, [])
                           if norm_name(e['name']) not in have]
                detail = f'{len(recs)}/{exp} records'
                if missing: detail += f"; missing ({len(missing)}): " + '、'.join(missing[:80])
                elif roster.get(str(year), {}).get(pref):
                    detail += '; roster names did not diff cleanly (name variants)'
                else:
                    detail += '; roster unavailable for this year, names of missing municipalities unknown'
                cat = '件数不足'
                if len(recs) == 0:
                    n_files = sum(1 for d in downloads.values()
                                  if d.get('pref_hint') == pref and d.get('status') == 'ok')
                    any_records = any(k[0] == pref for k in by_py)
                    if n_files == 0:
                        cat = 'インデックス下層未確定'
                    elif not any_records:
                        cat = '様式差異'
                        detail += f'; {n_files} file(s) were downloaded from the prefecture route but none matched the unified template for any year (press/related documents or a variant format)'
                exceptions.append({'category': cat, 'prefecture': pref, 'fiscal_year': year,
                    'area': None, 'detail': detail, 'source_url': None})
            elif len(recs) > exp:
                exceptions.append({'category': '件数超過', 'prefecture': pref, 'fiscal_year': year,
                    'area': None, 'detail': f'{len(recs)}/{exp} records (possible name variants or roster mismatch)',
                    'source_url': None})
        index['years'][str(year)] = yinfo
    # write data files
    for (pref, year), recs in sorted(by_py.items()):
        recs_sorted = sorted(recs, key=lambda r: (r.get('municipality_code') or '999999', r['area']))
        path = os.path.join(BASE, 'data', f'FY{year}-settlement_{SLUG[pref]}.json')
        json.dump(recs_sorted, open(path, 'w'), ensure_ascii=False, indent=1)
    json.dump(index, open(os.path.join(BASE, 'index.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(exceptions, open(os.path.join(BASE, 'exceptions.json'), 'w'), ensure_ascii=False, indent=1)
    return index, exceptions

def write_exceptions_md(exceptions, index):
    from collections import Counter, defaultdict
    lines = ['# 例外レジストリ（3周目後）', '',
             '検査・取得に外れ、残っているものの一覧。自動生成（src/full_run.py）。', '']
    by_cat = Counter(e['category'] for e in exceptions)
    lines.append('## カテゴリ別件数')
    for cat, n in by_cat.most_common(): lines.append(f'- {cat}: {n}')
    lines.append('')
    lines.append('## 年度別サマリ')
    for y, yi in index['years'].items():
        lines.append(f"- FY{y}: {yi['records_total']}/{yi['expected_total']} records")
    lines.append('')
    lines.append('## 県×年度の件数不足・未確定')
    for e in exceptions:
        if e['category'] in ('件数不足', 'インデックス下層未確定', '件数超過'):
            lines.append(f"- [{e['category']}] {e['prefecture']} FY{e['fiscal_year']}: {e['detail']}")
    lines.append('')
    lines.append('## 取得不可・様式差異（ファイル単位の集約）')
    for e in exceptions:
        if e['category'] in ('取得不可', '様式差異'):
            lines.append(f"- [{e['category']}] {e['prefecture']} FY{e['fiscal_year'] or '-'}: {e['detail']}")
    lines.append('')
    lines.append('## 検算不一致・必須欠落（レコード単位）')
    for e in exceptions:
        if e['category'] in ('検算不一致', '必須欠落', '経路重複・値不一致'):
            lines.append(f"- [{e['category']}] {e['prefecture']} {e['area']} FY{e['fiscal_year']}: {e['detail']}")
    open(os.path.join(BASE, 'exceptions.md'), 'w').write('\n'.join(lines) + '\n')

# ---------------- stage driver ----------------

def run_stage(year):
    state = {
        'pages': load_state('pages.json', {}),
        'downloads': load_state('downloads.json', {}),
        'parsed': load_state('parsed.json', {}),
        'roster': load_state('roster.json', {}),
        'stages': load_state('stages.json', []),
    }
    print(f'=== stage FY{year} ===', flush=True)
    mic = parse_mic_index(year)
    print(f"MIC index: {len(mic['pref_pages'])} pref pages, {len(mic['designated'])} designated cities, {len(mic['pref_zips'])} zips", flush=True)
    for pref, zu in mic['pref_zips'].items():
        build_roster(year, pref, zu, state['roster'])
    save_state('roster.json', state['roster'])
    print(f"roster FY{year}: " + ', '.join(f"{p}:{len(state['roster'].get(str(year), {}).get(p, []))}" for p in PREFS[:5]) + ' ...', flush=True)
    # crawl new pages
    sm = json.load(open(os.path.join(BASE, 'source_map.json')))
    expected = {p['prefecture']: p['municipality_count'] for p in sm['prefectures']}
    todo_pages = []
    for pref, url in mic['pref_pages'].items():
        if url not in state['pages']:
            todo_pages.append((pref, url))
    print(f'pages to crawl: {len(todo_pages)}', flush=True)
    for pref, url in todo_pages:
        res = crawl_page(url, expected.get(pref, 0))
        res['pref_hint'] = pref
        if res.get('error'):
            # do NOT persist a failed crawl: it would poison the page cache
            # and block retries. It is retried on the next stage run; the
            # shortfall surfaces in the count check / exception registry.
            print(f"  crawl FAILED {pref}: {res.get('error')} (not cached)", flush=True)
            continue
        state['pages'][url] = res
        print(f"  crawled {pref}: {len(res.get('files', []))} files, skipped_mixed={res.get('skipped_mixed_files', 0)}, err={res.get('error')}", flush=True)
        save_state('pages.json', state['pages'])
    # collect download items
    items = {}
    for url, pg in state['pages'].items():
        pref = pg.get('pref_hint')
        for f in pg.get('files', []):
            items[f['url']] = {'url': f['url'], 'pref': pref}
    for city, url in mic['designated'].items():
        items[url] = {'url': url, 'pref': DESIGNATED[city]}
    new_items = [it for u, it in items.items() if u not in state['downloads']]
    print(f'downloads: {len(items)} known, {len(new_items)} new', flush=True)
    if new_items:
        from concurrent.futures import as_completed
        done = 0
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(download_one, it): it for it in new_items}
            for fut in as_completed(futs):
                url, dinfo = fut.result()
                state['downloads'][url] = dinfo
                done += 1
                if done % 25 == 0:
                    print(f'  downloaded {done}/{len(new_items)} (last: {url[:90]})', flush=True)
                if done % 100 == 0:
                    save_state('downloads.json', state['downloads'])
        save_state('downloads.json', state['downloads'])
    ok_items = [(u, d) for u, d in state['downloads'].items() if d.get('status') == 'ok' and u not in state['parsed']]
    print(f'parsing: {len(ok_items)} new files', flush=True)
    if ok_items:
        from concurrent.futures import as_completed
        done = 0
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(parse_one, it): it for it in ok_items}
            for fut in as_completed(futs):
                url, pr = fut.result()
                state['parsed'][url] = pr
                done += 1
                if done % 100 == 0:
                    print(f'  parsed {done}/{len(ok_items)}', flush=True)
                    save_state('parsed.json', state['parsed'])
        save_state('parsed.json', state['parsed'])
    if year not in state['stages']: state['stages'].append(year)
    save_state('stages.json', state['stages'])
    index, exceptions = finalize(state)
    write_exceptions_md(exceptions, index)
    yi = index['years'][str(year)]
    print(f"FY{year}: {yi['records_total']}/{yi['expected_total']} records; exceptions total {len(exceptions)}", flush=True)
    return index, exceptions

if __name__ == '__main__':
    stage = sys.argv[1]
    if stage == 'all':
        for y in [2024, 2023, 2022, 2021, 2020]:
            run_stage(y)
    else:
        run_stage(int(stage.replace('FY', '')))
