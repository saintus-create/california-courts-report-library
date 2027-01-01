#!/usr/bin/env python3
"""Collect and resolve references from library transcripts. One hop by default.

Run from repository root:
  python3 scripts/expand_references.py --output work/reference-expansion
Requires pdftotext for PDFs. OCR is optional via ocrmypdf on scanned PDFs.
Output is a reviewable manifest and text, never changes original transcripts.
"""
import argparse
import concurrent.futures
import hashlib
import html
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

URL = re.compile(r'https?://[^\s<>"\]}\u201d]+', re.I)
# Named references are search leads. They are never treated as verified matches.
LEADS = re.compile(r'\b(?:Ohio Risk Assessment System(?:[– -]Pretrial Assessment Tool)?|'
                   r'Public Safety Assessment|Virginia Pretrial Risk Assessment Instrument(?:, Revised)?|'
                   r'Pretrial Risk Assessment Tool Validation|logistic regression|'
                   r'[^.\n]{0,65}\b(?:validation study|validation report|risk assessment instrument))\b', re.I)
MAX_BYTES = 25 * 1024 * 1024

def clean_url(raw):
    raw = html.unescape(raw).rstrip('.,;:!?)\'')
    try:
        p = urllib.parse.urlsplit(raw)
        if p.scheme.lower() not in ('http', 'https') or not p.hostname or p.username or p.password:
            return None
        if p.port not in (None, 80, 443):
            return None
        return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or '/', p.query, ''))
    except ValueError:
        return None

def public_url(url):
    url = clean_url(url)
    if not url:
        raise ValueError('invalid URL')
    p = urllib.parse.urlsplit(url)
    addresses = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('non-public address')
    return url

class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, public_url(newurl))

OPENER = urllib.request.build_opener(Redirects())

def fetch(url):
    url = public_url(url)
    req = urllib.request.Request(url, headers={'User-Agent': 'CourtLibraryResearch/1.0', 'Accept': '*/*'})
    with OPENER.open(req, timeout=25) as r:
        data = r.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError('document exceeds size limit')
        return r.url, r.headers.get_content_type(), data

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.links, self.title = [], [], []
        self.hidden = 0
        self.in_title = False
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'nav', 'footer'):
            self.hidden += 1
        if tag == 'title':
            self.in_title = True
        if tag == 'a':
            self.links.extend(v for k,v in attrs if k == 'href' and v)
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'nav', 'footer'):
            self.hidden = max(0, self.hidden - 1)
        if tag == 'title':
            self.in_title = False
    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)
        if self.in_title:
            self.title.append(data)

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def read_json(p, default):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return default

def atomic_json(p, value):
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(p)

def collect(root):
    catalog = read_json(root / 'catalog.json', {})
    refs, leads = {}, {}
    for report in catalog.get('reports', []):
        rid = report['id']
        path = root / report.get('text_url', '').lstrip('/')
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8', errors='replace').partition('--- TRANSCRIPT TEXT ---')[2]
        for match in URL.finditer(text):
            url = clean_url(match.group())
            if url:
                refs.setdefault(url, set()).add(rid)
        for match in re.finditer(r'10\.\d{4,9}/[^\s<>]+', text, re.I):
            leads.setdefault('DOI ' + match.group().rstrip('.,;)'), set()).add(rid)
        for match in re.finditer(r'[“"]([^”"\n]{15,180})[”"]', text):
            leads.setdefault(match.group(1).strip(), set()).add(rid)
        for match in LEADS.finditer(text):
            lead = ' '.join(match.group().split()).strip()
            if lead:
                leads.setdefault(lead, set()).add(rid)
    resources = read_json(root / 'cpl-resources.json', {})
    for r in resources.get('resources', []):
        url = clean_url(r.get('url', ''))
        if url:
            refs.setdefault(url, set()).add('CPL:' + r.get('title', '')[:100])
    return refs, leads

def extract(url, out):
    key = digest(url)
    record = {'url': url, 'status': 'error'}
    try:
        final, mime, data = fetch(url)
        record.update(final_url=final, content_type=mime)
        text = ''
        if data.startswith(b'%PDF'):
            if not shutil.which('pdftotext'):
                raise ValueError('pdftotext unavailable')
            pdf = out / (key + '.pdf')
            pdf.write_bytes(data)
            result = subprocess.run(['pdftotext', '-layout', str(pdf), '-'], capture_output=True, timeout=120)
            pdf.unlink(missing_ok=True)
            text = result.stdout.decode('utf-8', errors='replace')
            if len(text.strip()) < 100:
                record['status'] = 'needs_ocr'
                return record
        elif mime in ('text/html', 'application/xhtml+xml') or b'<html' in data[:1000].lower():
            page = Page()
            page.feed(data.decode('utf-8', errors='replace'))
            text = '\n'.join(x.strip() for x in page.parts if x.strip())
            record['title'] = ' '.join(page.title).strip()[:300]
            record['outgoing_links'] = sorted(set(filter(None, (
                clean_url(urllib.parse.urljoin(final, x)) for x in page.links))))[:2000]
        elif mime.startswith('text/'):
            text = data.decode('utf-8', errors='replace')
        else:
            record['status'] = 'unsupported'
            return record
        if not text.strip():
            record['status'] = 'empty'
            return record
        (out / (key + '.txt')).write_text(text, encoding='utf-8')
        record.update(status='extracted', text_file=key + '.txt', characters=len(text))
    except Exception as e:
        record['error'] = str(e)[:300]
    return record

def search_lead(lead):
    # Crossref provides candidates only. Generic methods are not document titles.
    if len(lead.split()) < 3:
        return []
    try:
        url = 'https://api.crossref.org/works?' + urllib.parse.urlencode({'query.bibliographic': lead, 'rows': 3})
        _, _, data = fetch(url)
        items = json.loads(data)['message']['items']
        return [{'title': (i.get('title') or [''])[0], 'url': i.get('URL'), 'score': i.get('score')}
                for i in items]
    except Exception:
        return []

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--public', type=Path, default=Path('public'))
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--inventory-only', action='store_true')
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--retry', action='store_true', help='Retry failed URLs')
    ap.add_argument('--search-leads', action='store_true', help='Look up named leads in Crossref')
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    refs, leads = collect(args.public)
    atomic_json(args.output / 'inventory.json', {'urls': {u: sorted(v) for u,v in refs.items()},
                                                  'named_leads': {u: sorted(v) for u,v in leads.items()}})
    print(f'{len(refs)} normalized URLs, {len(leads)} named leads', flush=True)
    if args.inventory_only:
        return
    manifest = args.output / 'manifest.json'
    records = read_json(manifest, {})
    todo = [u for u in refs if u not in records or (args.retry and records[u]['status'] != 'extracted')]
    if args.limit:
        todo = todo[:args.limit]
    # Pace request starts and limit concurrent connections.
    def run(u):
        time.sleep(0.5)
        return extract(u, args.output)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(args.workers, 5))) as pool:
        for n, record in enumerate(pool.map(run, todo), 1):
            records[record['url']] = record
            if n % 10 == 0:
                atomic_json(manifest, records)
                print(f'{n}/{len(todo)} processed', flush=True)
    atomic_json(manifest, records)
    if args.search_leads:
        candidates = read_json(args.output / 'lead-candidates.json', {})
        for lead in leads:
            if lead not in candidates:
                candidates[lead] = search_lead(lead)
                time.sleep(1)
                atomic_json(args.output / 'lead-candidates.json', candidates)
    with (args.output / 'combined.txt').open('w', encoding='utf-8') as f:
        for url, rec in records.items():
            f.write(f"\n=== {url} ===\nStatus: {rec['status']}\nRelated reports: {', '.join(sorted(refs.get(url, [])))}\n")
            f.write('Final URL: ' + rec.get('final_url', '') + '\n')
            if rec.get('text_file'):
                f.write((args.output / rec['text_file']).read_text(encoding='utf-8'))
    print('Finished. Review manifest and candidate matches before publication.', flush=True)

if __name__ == '__main__':
    main()
