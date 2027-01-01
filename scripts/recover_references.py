#!/usr/bin/env python3
"""Find replacement locations for failed URLs and search named references.
Search results are candidates, never silently substituted for original sources.
Run after expand_references.py with the same --output directory.
"""
import argparse
import concurrent.futures
import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from expand_references import fetch, atomic_json, read_json, clean_url

def search(query):
    url = 'https://www.bing.com/search?' + urllib.parse.urlencode({'q': query, 'format': 'rss'})
    try:
        _, _, data = fetch(url)
        root = ET.fromstring(data)
        words = set(re.findall(r'[a-z0-9]{4,}', query.lower())) - {'site', 'courts', 'http', 'https', 'gov'}
        return [{'title': x.findtext('title', ''), 'url': clean_url(x.findtext('link', '')),
                 'description': x.findtext('description', '')[:500]} for x in root.findall('.//item')[:5]
                if clean_url(x.findtext('link', '')) and len(words & set(re.findall(r'[a-z0-9]{4,}', x.findtext('title', '').lower()))) >= min(2, len(words)) and words]
    except Exception as e:
        return [{'error': str(e)[:200]}]

def url_query(url):
    p = urllib.parse.urlsplit(url)
    name = urllib.parse.unquote(p.path.rsplit('/', 1)[-1])
    name = re.sub(r'\.(pdf|html?|aspx|docx?)$', '', name, flags=re.I)
    name = ' '.join(re.sub(r'[_-]+', ' ', name).split())
    return ('site:courts.ca.gov ' if p.hostname and p.hostname.endswith('courts.ca.gov') else '') + (name or p.hostname or url) + (' ' + urllib.parse.unquote(p.query) if p.query else '')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    manifest = read_json(args.output / 'manifest.json', {})
    inventory = read_json(args.output / 'inventory.json', {})
    results = read_json(args.output / 'recovery-candidates.json', {})
    jobs = [(u, url_query(u)) for u,r in manifest.items() if r.get('status') != 'extracted']
    jobs += [(lead, lead) for lead in inventory.get('named_leads', {})]
    jobs = [(k,q) for k,q in jobs if k not in results]
    if args.limit:
        jobs = jobs[:args.limit]
    for n,(key,query) in enumerate(jobs, 1):
        results[key] = {'query': query, 'candidates': search(query), 'verified': False}
        atomic_json(args.output / 'recovery-candidates.json', results)
        time.sleep(1)
        if n % 25 == 0:
            print(f'{n}/{len(jobs)} searched', flush=True)
    print('Candidate search complete. Verify matches before importing.', flush=True)

if __name__ == '__main__':
    main()
