# -*- coding: utf-8 -*-
"""Round-2 residual pass (scope 3): mechanical routes only.

A. Re-parse cached files that failed in round 1 for reasons now fixed:
   sheet-name variants (trailing space / ● / (新) / numbering) and missing
   xlrd for .xls files.
B. Retry downloads that failed in round 1 (timeout / 403 / proxy / deadline)
   once, plus files whose cached content is an HTML page masquerading as
   .xlsx (BadZipFile), through the same per-host politeness gate.
Then finalize + regenerate index/exceptions. No hand-corrected values.
By Melnus."""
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

    # --- B first: retry failed / masquerading downloads ---
    retry = []
    for url, d in state['downloads'].items():
        if d.get('status') == 'error':
            err = str(d.get('error'))
            if 'HTTP 404' in err or 'HTTP 410' in err:
                continue
            retry.append({'url': url, 'pref': d.get('pref_hint')})
    html_masq = []
    for url, pr in state['parsed'].items():
        if 'BadZipFile' in str(pr.get('error', '')):
            d = state['downloads'].get(url, {})
            p = d.get('path')
            if p and os.path.exists(p):
                with open(p, 'rb') as f:
                    magic = f.read(15)
                if magic.startswith(b'<!DOCTYPE') or magic.startswith(b'<html'):
                    html_masq.append({'url': url, 'pref': d.get('pref_hint')})
                    # remove cached HTML so download_round2 fetches fresh
                    try: os.remove(p)
                    except OSError: pass
                    state['downloads'][url] = {'path': None, 'status': 'error',
                                                'error': 'html_masquerade', 'pref_hint': d.get('pref_hint')}
    print(f'retry downloads: {len(retry)} failed + {len(html_masq)} html-masquerade', flush=True)
    todo = retry + html_masq
    done = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(download_round2, it): it for it in todo}
        for fut in as_completed(futs):
            url, dinfo = fut.result()
            state['downloads'][url] = dinfo
            done += 1
            if done % 25 == 0:
                print(f'  retried {done}/{len(todo)}', flush=True)
                fr.save_state('downloads.json', state['downloads'])
    fr.save_state('downloads.json', state['downloads'])
    ok_retry = sum(1 for it in todo if state['downloads'].get(it['url'], {}).get('status') == 'ok')
    print(f'retry ok: {ok_retry}/{len(todo)}', flush=True)

    # --- A: re-parse failures (template variants / xlrd) + newly downloaded ---
    reparse = []
    for url, pr in state['parsed'].items():
        if 'error' in pr:
            err = str(pr['error'])
            if 'template sheets missing' in err or 'xlrd' in err or 'BadZipFile' in err:
                d = state['downloads'].get(url, {})
                if d.get('status') == 'ok' and d.get('path') and os.path.exists(d['path']):
                    reparse.append((url, d))
    for it in todo:
        d = state['downloads'].get(it['url'], {})
        if d.get('status') == 'ok' and (it['url'], d) not in reparse:
            reparse.append((it['url'], d))
    # dedupe by url
    seen, uniq = set(), []
    for url, d in reparse:
        if url not in seen:
            seen.add(url); uniq.append((url, d))
    print(f're-parse candidates: {len(uniq)}', flush=True)
    done = fixed = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fr.parse_one, it): it for it in uniq}
        for fut in as_completed(futs):
            url, pr = fut.result()
            old = state['parsed'].get(url, {})
            state['parsed'][url] = pr
            done += 1
            if 'error' in old and 'error' not in pr:
                fixed += 1
            if done % 100 == 0:
                print(f'  re-parsed {done}/{len(uniq)} (fixed {fixed})', flush=True)
                fr.save_state('parsed.json', state['parsed'])
    fr.save_state('parsed.json', state['parsed'])
    print(f're-parse done: {done}, newly parseable: {fixed}', flush=True)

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
