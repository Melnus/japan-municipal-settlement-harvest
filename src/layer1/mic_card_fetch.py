# -*- coding: utf-8 -*-
"""MIC 市町村決算カード route (Tier 1): download the per-prefecture
card workbooks for the years/prefectures that still have missing
municipalities, and dump their sheet structure for inspection.
Downloads go through full_run.fetch (per-host gate). By Melnus."""
import json, os, re, sys
from urllib.parse import urljoin

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr

PAGES = {
    2021: 'https://www.soumu.go.jp/iken/zaisei/card-22.html',
    2022: 'https://www.soumu.go.jp/iken/zaisei/card-23.html',
    2023: 'https://www.soumu.go.jp/iken/zaisei/card-24.html',
    2024: 'https://www.soumu.go.jp/iken/zaisei/card-25.html',
}
WANT = {2021: ['沖縄県'], 2022: ['奈良県', '高知県'],
        2023: ['奈良県', '高知県'], 2024: ['北海道']}
OUTDIR = os.path.join(BASE, 'sources_mic_card')
os.makedirs(OUTDIR, exist_ok=True)

def page_file_links(year):
    url = PAGES[year]
    status, content, err = fr.fetch(url)
    if content is None:
        raise RuntimeError(f'{url}: {err}')
    html = fr.decode(content)
    p = fr.LinkParser(); p.feed(html)
    links = [(urljoin(url, h), t.strip()) for h, t in p.links]
    return [(u, t) for u, t in links
            if re.search(r'\.(xlsx|xls|zip|pdf)$', u.split('?')[0], re.I)]

def pref_files(year, pref, links):
    """xlsx files belonging to `pref`: those following its ■pref PDF
    anchor up to the next ■ anchor. Hokkaido is the leading block
    (before ■青森県) and is split into parts 1/2."""
    out = []
    if pref == '北海道':
        for u, t in links:
            if t.startswith('■'):
                break
            if u.endswith('.xlsx'):
                out.append(u)
        return out
    seen = False
    for u, t in links:
        if t == '■' + pref:
            seen = True
            continue
        if seen and t.startswith('■'):
            break
        if seen and u.endswith('.xlsx'):
            out.append(u)
    return out

def main():
    plan = {}
    for year, prefs in WANT.items():
        links = page_file_links(year)
        for pref in prefs:
            urls = pref_files(year, pref, links)
            plan[f'{year}:{pref}'] = urls
            print(f'FY{year} {pref}: {urls}', flush=True)
    json.dump(plan, open(os.path.join(BASE, 'mic_card_plan.json'), 'w'),
              ensure_ascii=False, indent=1)
    for key, urls in plan.items():
        year, pref = key.split(':')
        for i, u in enumerate(urls):
            name = f'FY{year}_{fr.SLUG[pref]}_card{i+1}.xlsx'
            path = os.path.join(OUTDIR, name)
            if os.path.exists(path) and os.path.getsize(path) > 0:
                print(f'  cached {name} ({os.path.getsize(path)} bytes)', flush=True)
                continue
            status, content, err = fr.fetch(u, binary=True)
            if content is None:
                print(f'  FAILED {u}: {err}', flush=True)
                continue
            with open(path, 'wb') as f:
                f.write(content)
            print(f'  saved {name} ({len(content)} bytes) from {u}', flush=True)

if __name__ == '__main__':
    main()
