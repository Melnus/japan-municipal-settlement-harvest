# -*- coding: utf-8 -*-
"""Probe MIC 市町村決算カード per-year pages (card-21..card-25) and list
the per-prefecture file links for the prefectures we need.
Downloads go through full_run.fetch (per-host gate). By Melnus."""
import json, os, re, sys
from urllib.parse import urljoin

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr

PAGES = {
    2020: 'https://www.soumu.go.jp/iken/zaisei/card-21.html',
    2021: 'https://www.soumu.go.jp/iken/zaisei/card-22.html',
    2022: 'https://www.soumu.go.jp/iken/zaisei/card-23.html',
    2023: 'https://www.soumu.go.jp/iken/zaisei/card-24.html',
    2024: 'https://www.soumu.go.jp/iken/zaisei/card-25.html',
}
WANT = {2021: ['沖縄県'], 2022: ['奈良県', '高知県'],
        2023: ['奈良県', '高知県'], 2024: ['北海道']}

def main():
    out = {}
    for year in (2021, 2022, 2023, 2024):
        url = PAGES[year]
        status, content, err = fr.fetch(url)
        if content is None:
            print(f'FY{year}: FETCH FAILED {err}', flush=True)
            continue
        html = fr.decode(content)
        p = fr.LinkParser(); p.feed(html)
        links = [(urljoin(url, h), t) for h, t in p.links]
        file_links = [(u, t) for u, t in links
                      if re.search(r'\.(xlsx|xls|zip|pdf)(\?|$)', u, re.I)]
        print(f'=== FY{year} {url}: {len(links)} links, {len(file_links)} file links ===', flush=True)
        for u, t in file_links:
            print('  ', t[:40], '->', u, flush=True)
        out[year] = [{'url': u, 'text': t} for u, t in file_links]
    path = os.path.join(BASE, 'mic_card_links.json')
    json.dump(out, open(path, 'w'), ensure_ascii=False, indent=1)
    print('wrote', path, flush=True)

if __name__ == '__main__':
    main()
