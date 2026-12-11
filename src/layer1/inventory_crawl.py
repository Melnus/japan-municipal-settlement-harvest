# -*- coding: utf-8 -*-
"""Crawl each prefecture's fiscal-materials page (linked from MIC FY2024 index)
and record: HTTP status, linked file formats, distribution form, years mentioned.
Failures are recorded, never hidden. By Melnus / Harvester project."""
import json, re, sys, time
import requests
from html.parser import HTMLParser
from urllib.parse import urljoin

MIC_LINKS = "/tmp/mic_r06_links.json"
OUT = "/tmp/inventory_raw.json"

class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.links=[]; self.cur=None; self.txt=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            d=dict(attrs); self.cur=d.get('href'); self.txt=[]
    def handle_data(self,data):
        if self.cur is not None: self.txt.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.cur is not None:
            self.links.append((self.cur,''.join(self.txt).strip())); self.cur=None

def decode(content, ctype):
    for enc in ('utf-8','shift_jis','euc_jp'):
        try: return content.decode(enc)
        except Exception: pass
    return content.decode('utf-8', errors='ignore')

def main():
    mic=json.load(open(MIC_LINKS))
    results={}
    s=requests.Session(); s.headers['User-Agent']='Mozilla/5.0 (municipal-settlement-harvest; +https://github.com/Melnus/japan-municipal-settlement-harvest)'
    for pref,info in mic.items():
        url=info['page_url'].strip()
        rec={'page_url':url,'mic_zip_url':info.get('zip_url')}
        try:
            r=s.get(url, timeout=30)
            rec['http_status']=r.status_code
            if r.status_code!=200:
                rec['error']=f"HTTP {r.status_code}"
                results[pref]=rec; print(pref, rec['error']); continue
            html=decode(r.content, r.headers.get('Content-Type',''))
            p=LinkParser(); p.feed(html)
            files=[]
            for href,text in p.links:
                full=urljoin(url,href)
                low=full.lower().split('?')[0]
                ext=None
                for e in ('.xlsx','.xls','.pdf','.zip'):
                    if low.endswith(e): ext=e; break
                if ext: files.append({'url':full,'text':text[:60],'ext':ext})
            rec['file_link_count']=len(files)
            from collections import Counter
            rec['formats']=dict(Counter(f['ext'] for f in files))
            rec['sample_files']=[f['url'] for f in files[:5]]
            # years mentioned in page text
            text=re.sub(r'<[^>]+>',' ',html)
            years=sorted(set(re.findall(r'令和\s*(\d+)\s*年度', text)))
            rec['reiwa_years_mentioned']=[int(y) for y in years]
            rec['has_r6'] = 6 in rec['reiwa_years_mentioned']
            results[pref]=rec
            print(pref, r.status_code, rec['formats'], 'links', len(files), 'years', rec['reiwa_years_mentioned'][-3:])
        except Exception as e:
            rec['error']=repr(e); results[pref]=rec; print(pref,'ERROR',e)
        time.sleep(0.3)
    json.dump(results, open(OUT,'w'), ensure_ascii=False, indent=1)
if __name__=='__main__': main()
