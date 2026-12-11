# -*- coding: utf-8 -*-
"""Toyama FY2023 recovery: the prefecture page r5zaiseijoukyou.html is gone
(404) and absent from the prefecture's year list, but a Wayback Machine
snapshot (20250718110905) preserves it with 15 municipality Excel links.
Download the original prefecture file URLs from that snapshot, parse, and
re-finalize. By Melnus."""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr
from round2 import download_round2

SNAPSHOT = ('https://web.archive.org/web/20250718110905id_/'
            'https://www.pref.toyama.jp/140403/r5zaiseijoukyou.html')
PAGE = 'https://www.pref.toyama.jp/140403/r5zaiseijoukyou.html'

def main():
    state = {
        'pages': fr.load_state('pages.json', {}),
        'downloads': fr.load_state('downloads.json', {}),
        'parsed': fr.load_state('parsed.json', {}),
        'roster': fr.load_state('roster.json', {}),
        'stages': fr.load_state('stages.json', []),
    }
    status, content, err = fr.fetch(SNAPSHOT)
    if content is None:
        print(f'snapshot fetch failed: {err}', flush=True)
        return
    html = fr.decode(content)
    p = fr.LinkParser(); p.feed(html)
    items = []
    for href, text in p.links:
        full = urljoin(PAGE, href)
        if full.lower().split('?')[0].endswith(('.xlsx', '.xls')):
            # original prefecture file URLs are 404 now; the Wayback
            # snapshot's archived copies are alive, so fetch those.
            items.append({'url': 'https://web.archive.org/web/20250718110905id_/' + full,
                          'pref': '富山県'})
    print(f'toyama FY2023 items from snapshot: {len(items)}', flush=True)
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(download_round2, it): it for it in items}
        for fut in as_completed(futs):
            url, dinfo = fut.result()
            state['downloads'][url] = dinfo
    fr.save_state('downloads.json', state['downloads'])
    ok = [(it['url'], state['downloads'][it['url']]) for it in items
          if state['downloads'].get(it['url'], {}).get('status') == 'ok']
    print(f'downloads ok: {len(ok)}/{len(items)}', flush=True)
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fr.parse_one, it): it for it in ok}
        for fut in as_completed(futs):
            url, pr = fut.result()
            state['parsed'][url] = pr
    fr.save_state('parsed.json', state['parsed'])
    index, exceptions = fr.finalize(state)
    fr.write_exceptions_md(exceptions, index)
    total = sum(y['records_total'] for y in index['years'].values())
    print(f'after: {total} records; exceptions {len(exceptions)}', flush=True)
    print('toyama FY2023:', index['years']['2023']['prefectures']['富山県'], flush=True)

if __name__ == '__main__':
    main()
