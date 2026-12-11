# -*- coding: utf-8 -*-
"""Chiba FY2020 fallback: WARP archive URLs returned HTTP 403, but the
original prefecture URLs recorded in link_map_residual.json are alive.
Download those 53 files, parse, and re-finalize. By Melnus."""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'src'))
import full_run as fr
from round2 import download_round2

def main():
    state = {
        'pages': fr.load_state('pages.json', {}),
        'downloads': fr.load_state('downloads.json', {}),
        'parsed': fr.load_state('parsed.json', {}),
        'roster': fr.load_state('roster.json', {}),
        'stages': fr.load_state('stages.json', []),
    }
    lm = json.load(open(os.path.join(BASE, 'link_map_residual.json')))
    items = [{'url': link['original_url'], 'pref': '千葉県'}
             for link in lm['prefectures']['千葉県']['2020']['links']
             if link.get('original_url')]
    print(f'chiba FY2020 original-url items: {len(items)}', flush=True)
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
    print('chiba FY2020:', index['years']['2020']['prefectures']['千葉県'], flush=True)

if __name__ == '__main__':
    main()
