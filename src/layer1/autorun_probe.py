# -*- coding: utf-8 -*-
"""M1 (Stage 4) publication probe.

Lightly checks whether a NEW fiscal year has been published on the two
supply routes the pipeline depends on:

1. MIC 市町村決算カード — the per-year pages are card-NN.html under
   https://www.soumu.go.jp/iken/zaisei/ (card-21 = FY2020 ...
   card-25 = FY2024, so FY = NN + 1999). The probe fetches the index
   page (card.html) and, as a cross-check, the candidate next-year page
   itself; the candidate counts as published only when the page loads
   AND carries at least one per-prefecture workbook link.
2. e-Stat 地方財政状況調査 個別データ (toukei 00200251, 市町村分) —
   survey year = FY + 1 (FY2024 settlements are survey year 2025).
   The probe fetches page 1 of the dataset listing for the candidate
   survey year; a non-zero dataset count means published.

All requests honour the project politeness rules: >=1.1 s between
request starts to the same host, one connection at a time, at most 2
retries. MIC traffic goes through full_run.fetch (the shared per-host
gate); e-Stat uses an equivalent local gate. Each target host's
robots.txt is checked before fetching (see robots_check); URLs it
disallows are skipped, and every check is logged to
state/autorun_robots_log.jsonl.

State is kept in state/autorun_state.json; every probe appends one
line to state/autorun_probe_log.jsonl. The last stdout line is a
machine-readable summary:  PROBE_RESULT {json}
Exit code: 0 = probe completed (change or not), 1 = probe failed.
By Melnus.
"""
import json, os, re, sys, time
from urllib.parse import urljoin

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr

STATE_DIR = os.path.join(BASE, 'state')
STATE_PATH = os.path.join(STATE_DIR, 'autorun_state.json')
LOG_PATH = os.path.join(STATE_DIR, 'autorun_probe_log.jsonl')

CARD_INDEX = 'https://www.soumu.go.jp/iken/zaisei/card.html'
CARD_PAGE = 'https://www.soumu.go.jp/iken/zaisei/card-{nn}.html'
ESTAT_LIST = (
    'https://www.e-stat.go.jp/stat-search/files?layout=dataset&cycle=7'
    '&year={year}0&month=0&toukei=00200251&tstat=000001077755'
    '&tclass1=000001077756&tclass2=000001077757&tclass3val=0&page=1'
)


# ---------------- robots.txt ----------------

UA = ('Mozilla/5.0 (municipal-settlement-harvest; '
      '+https://github.com/Melnus/japan-municipal-settlement-harvest)')
UA_TOKEN = 'municipal-settlement-harvest'
ROBOTS_LOG_PATH = os.path.join(STATE_DIR, 'autorun_robots_log.jsonl')
_robots_cache = {}
robots_events = []


def _robots_fetch_text(url):
    """Fetch /robots.txt for url's host through the politeness gate.
    Returns (text_or_None, status): 'ok', 'not_found' (no robots.txt,
    i.e. no restrictions) or 'unreachable' (could not be confirmed)."""
    from urllib.parse import urlparse
    p = urlparse(url)
    robots_url = f'{p.scheme}://{p.netloc}/robots.txt'
    if 'e-stat.go.jp' in p.netloc:
        import requests
        session = requests.Session()
        session.headers.update({'User-Agent': UA})
        r = _estat_get(session, robots_url)
        if r is None:
            return None, 'unreachable'
        return r.text, 'ok'
    status, content, err = fr.fetch(robots_url)
    if content is not None:
        return fr.decode(content), 'ok'
    if err and '404' in str(err):
        return '', 'not_found'
    return None, 'unreachable'


def robots_check(url):
    """Check the host's robots.txt for url. Returns an event dict
    {checked_at, url, host, robots_status, allowed}: allowed is
    True/False when robots.txt was read, None when it could not be
    confirmed (callers then proceed, but the fact is logged). Every
    check is appended to state/autorun_robots_log.jsonl and to the
    module-level robots_events list."""
    import urllib.robotparser
    from urllib.parse import urlparse
    p = urlparse(url)
    host = f'{p.scheme}://{p.netloc}'
    if host not in _robots_cache:
        text, status = _robots_fetch_text(url)
        entry = {'status': status, 'parser': None}
        if text is not None:
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(text.splitlines())
            entry['parser'] = rp
        _robots_cache[host] = entry
    entry = _robots_cache[host]
    allowed = None
    if entry['parser'] is not None:
        allowed = entry['parser'].can_fetch(UA_TOKEN, url)
    ev = {'checked_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
          'url': url, 'host': host,
          'robots_status': entry['status'], 'allowed': allowed}
    robots_events.append(ev)
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(ROBOTS_LOG_PATH, 'a') as f:
            f.write(json.dumps(ev, ensure_ascii=False) + '\n')
    except OSError:
        pass
    return ev


def robots_allowed(url):
    """True unless robots.txt explicitly disallows url."""
    return robots_check(url)['allowed'] is not False


def fy_of_card(nn):
    return nn + 1999


def known_layer1_years():
    years = set()
    ddir = os.path.join(BASE, 'data')
    if os.path.isdir(ddir):
        for name in os.listdir(ddir):
            m = re.match(r'FY(\d{4})-settlement_', name)
            if m:
                years.add(int(m.group(1)))
    return sorted(years)


def known_layer15_survey_years():
    years = set()
    ldir = os.path.join(BASE, 'layer15')
    if os.path.isdir(ldir):
        for name in os.listdir(ldir):
            m = re.match(r'FY(\d{4})-layer15\.json$', name)
            if m:
                years.add(int(m.group(1)) + 1)  # survey year = FY + 1
    return sorted(years)


# ---------------- MIC card probe ----------------

def probe_mic(next_fy):
    """Returns dict for the candidate next fiscal year."""
    nn = next_fy - 1999
    page_url = CARD_PAGE.format(nn=nn)
    out = {'candidate_fiscal_year': next_fy, 'candidate_page': page_url,
           'listed_on_index': None, 'page_loads': False,
           'workbook_links': 0, 'published': False, 'error': None}
    # 1) index page: which card-NN pages are listed? Match on resolved
    # URLs with an exact /card-NN.html path tail — a bare regex over the
    # HTML also catches similarity_card-NN.html （類似団体比較カード）,
    # which is a different series (false positive found in dry run).
    disallowed = []
    if robots_allowed(CARD_INDEX):
        status, content, err = fr.fetch(CARD_INDEX)
        if content is not None:
            html = fr.decode(content)
            p0 = fr.LinkParser(); p0.feed(html)
            listed = sorted({int(m.group(1)) for h, _t in p0.links
                             for m in [re.search(r'/card-(\d+)\.html$',
                                                 urljoin(CARD_INDEX, h).split('?')[0])]
                             if m})
            out['index_card_pages'] = listed
            out['listed_on_index'] = nn in listed
        else:
            out['index_error'] = err
    else:
        disallowed.append(CARD_INDEX)
    # 2) the candidate page itself
    if not robots_allowed(page_url):
        disallowed.append(page_url)
        out['robots_disallowed'] = disallowed
        return out
    if disallowed:
        out['robots_disallowed'] = disallowed
    status, content, err = fr.fetch(page_url)
    if content is None:
        out['error'] = err
        return out
    html = fr.decode(content)
    p = fr.LinkParser(); p.feed(html)
    links = [(urljoin(page_url, h), t.strip()) for h, t in p.links]
    file_links = [(u, t) for u, t in links
                  if re.search(r'\.(xlsx|xls|zip)$', u.split('?')[0], re.I)]
    out['page_loads'] = True
    out['workbook_links'] = len(file_links)
    out['published'] = len(file_links) > 0
    return out


# ---------------- e-Stat probe ----------------

_estat_last = [0.0]


def _estat_get(session, url):
    import requests
    for attempt in range(3):  # initial + max 2 retries
        wait = 1.15 - (time.time() - _estat_last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            r = session.get(url, timeout=90)
            _estat_last[0] = time.time()
            if r.status_code == 200:
                return r
        except requests.RequestException:
            _estat_last[0] = time.time()
        time.sleep(2.0)
    return None


class _DatasetListingParser(fr.HTMLParser):
    """Stdlib stand-in for layer15_catalog.parse_page (which needs
    beautifulsoup4, not installed in this environment). Extracts the
    same record shape: {title, updated, files{kind:{statInfId,label}}}
    from e-Stat dataset-listing <article> blocks."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.records = []
        self._art = None      # {'lines': [], 'files': {}}
        self._anchor = None   # {'href': str, 'text': []}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'article' and \
                'stat-resource_list-item-dataset' in a.get('class', ''):
            self._art = {'lines': [], 'files': {}}
        elif tag == 'a' and self._art is not None:
            href = a.get('href', '')
            if 'file-download' in href:
                self._anchor = {'href': href, 'text': []}

    def handle_data(self, data):
        if self._art is None:
            return
        t = data.strip()
        if t:
            self._art['lines'].append(t)
        if self._anchor is not None and t:
            self._anchor['text'].append(t)

    def handle_endtag(self, tag):
        if tag == 'a' and self._anchor is not None and self._art is not None:
            m = re.search(r'statInfId=([0-9]+)&fileKind=(\d+)',
                          self._anchor['href'])
            if m:
                self._art['files'][m.group(2)] = {
                    'statInfId': m.group(1),
                    'label': ''.join(self._anchor['text']).strip()}
            self._anchor = None
        elif tag == 'article' and self._art is not None:
            lines = self._art['lines']
            updated = ''
            for j, t in enumerate(lines):
                if t == '公開（更新）日' and j + 1 < len(lines):
                    updated = lines[j + 1]
            self.records.append({
                'title': lines[-1] if lines else '',
                'updated': updated, 'files': self._art['files']})
            self._art = None


def estat_parse_listing(html):
    p = _DatasetListingParser()
    p.feed(html)
    return p.records


def probe_estat(next_survey_year):
    import requests
    out = {'candidate_survey_year': next_survey_year,
           'candidate_fiscal_year': next_survey_year - 1,
           'dataset_items_on_page1': 0, 'published': False,
           'error': None}
    url = ESTAT_LIST.format(year=next_survey_year)
    out['url'] = url
    if not robots_allowed(url):
        out['robots_disallowed'] = True
        return out
    session = requests.Session()
    session.headers.update({'User-Agent': UA})
    r = _estat_get(session, url)
    if r is None:
        out['error'] = 'fetch failed (see retries)'
        return out
    items = estat_parse_listing(r.text)
    out['dataset_items_on_page1'] = len(items)
    out['published'] = len(items) > 0
    return out


# ---------------- main ----------------

def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    l1_years = known_layer1_years()
    l15_years = known_layer15_survey_years()
    latest_fy = max(l1_years) if l1_years else None
    latest_sy = max(l15_years) if l15_years else None
    result = {
        'probed_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'known_layer1_years': l1_years,
        'known_layer15_survey_years': l15_years,
    }
    failed = True
    if latest_fy is not None:
        mic = probe_mic(latest_fy + 1)
        result['mic_card'] = mic
        failed = failed and mic.get('error') is not None \
            and not mic.get('page_loads')
    if latest_sy is not None:
        est = probe_estat(latest_sy + 1)
        result['estat'] = est
        failed = failed and est.get('error') is not None
    result['change_detected'] = bool(
        result.get('mic_card', {}).get('published') or
        result.get('estat', {}).get('published'))
    result['probe_ok'] = not failed
    result['robots'] = robots_events

    with open(STATE_PATH, 'w') as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    with open(LOG_PATH, 'a') as f:
        f.write(json.dumps(result, ensure_ascii=False) + '\n')

    mic = result.get('mic_card', {})
    est = result.get('estat', {})
    print(f"MIC card FY{mic.get('candidate_fiscal_year')}: "
          f"index listed={mic.get('listed_on_index')}, "
          f"page loads={mic.get('page_loads')}, "
          f"workbook links={mic.get('workbook_links')}, "
          f"published={mic.get('published')}"
          + (f", error={mic.get('error')}" if mic.get('error') else ''))
    print(f"e-Stat survey {est.get('candidate_survey_year')} "
          f"(FY{est.get('candidate_fiscal_year')}): "
          f"datasets on page1={est.get('dataset_items_on_page1')}, "
          f"published={est.get('published')}"
          + (f", error={est.get('error')}" if est.get('error') else ''))
    print(f"change_detected={result['change_detected']}")
    print('PROBE_RESULT ' + json.dumps(result, ensure_ascii=False))
    return 0 if result['probe_ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
