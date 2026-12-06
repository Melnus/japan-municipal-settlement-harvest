# -*- coding: utf-8 -*-
"""Round-2 residual link-map download: prefectures beyond the top-6 gaps,
links confirmed by the link-search pass (link_map_residual.json).
Same mechanics as round2.py: per-host politeness gate via full_run.fetch,
unified-template parsers, finalize() integration with dedupe by
(prefecture, area, year). No hand-corrected values. By Melnus."""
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
    before = json.load(open(os.path.join(BASE, 'index.json')))
    before_total = sum(y['records_total'] for y in before['years'].values())
    print(f'before: {before_total} records', flush=True)

    lm = json.load(open(os.path.join(BASE, 'link_map_residual.json')))
    items, seen = [], set()
    for pref, years in lm['prefectures'].items():
        for y, d in years.items():
            for link in d.get('links', []):
                url = link['url']
                if url in seen:
                    continue
                seen.add(url)
                items.append({'url': url, 'pref': pref, 'group': f'{pref} FY{y}'})
    print(f'residual link items: {len(items)}', flush=True)

    todo = [it for it in items
            if not (state['downloads'].get(it['url'], {}).get('status') == 'ok'
                    and os.path.exists(state['downloads'][it['url']].get('path') or ''))]
    print(f'to download (not cached ok): {len(todo)}', flush=True)
    done = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(download_round2, it): it for it in todo}
        for fut in as_completed(futs):
            url, dinfo = fut.result()
            state['downloads'][url] = dinfo
            done += 1
            if done % 25 == 0:
                print(f'  downloaded {done}/{len(todo)}', flush=True)
                fr.save_state('downloads.json', state['downloads'])
    fr.save_state('downloads.json', state['downloads'])
    ok = sum(1 for it in items if state['downloads'].get(it['url'], {}).get('status') == 'ok')
    print(f'downloads ok: {ok}/{len(items)}', flush=True)

    parse_todo = [(it['url'], state['downloads'][it['url']]) for it in items
                  if state['downloads'].get(it['url'], {}).get('status') == 'ok']
    done = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(fr.parse_one, it): it for it in parse_todo}
        for fut in as_completed(futs):
            url, pr = fut.result()
            state['parsed'][url] = pr
            done += 1
            if done % 100 == 0:
                print(f'  parsed {done}/{len(parse_todo)}', flush=True)
                fr.save_state('parsed.json', state['parsed'])
    fr.save_state('parsed.json', state['parsed'])

    index, exceptions = fr.finalize(state)
    fr.write_exceptions_md(exceptions, index)
    after_total = sum(y['records_total'] for y in index['years'].values())
    print(f'after: {after_total} records (+{after_total - before_total}); exceptions {len(exceptions)}', flush=True)
    for y in sorted(index['years']):
        b = before['years'][y]['records_total']
        a = index['years'][y]['records_total']
        print(f'  FY{y}: {b} -> {a} (+{a - b})', flush=True)

if __name__ == '__main__':
    main()
