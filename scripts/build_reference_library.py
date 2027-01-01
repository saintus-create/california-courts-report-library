"""Expand bundled reference snapshots into static, attributed reading aids."""
import html
import gzip
import json
from pathlib import Path

def build_references(public, origin):
    source = Path(__file__).resolve().parent.parent / 'reference-data'
    out = public / 'reference-text'
    out.mkdir(exist_ok=True)
    pages = public / "references"
    pages.mkdir(exist_ok=True)
    index = []
    for part in sorted(source.glob('part-*.json.gz')):
        with gzip.open(part, 'rt', encoding='utf-8') as f:
            entries = json.load(f)
        for entry in entries:
            text = entry.pop('text')
            rid = entry['id']
            entry['text_url'] = '/reference-text/' + rid + '.txt'
            entry['page_url'] = origin + '/references/' + rid + '.html'
            esc = html.escape
            links = ' '.join('<a href="/#report-' + i + '">Report ' + i + '</a>' for i in entry['related'] if i.isdigit())
            page = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                    '<title>' + esc(entry['title']) + ' | California Courts Report Library</title>'
                    '<link rel="canonical" href="' + esc(entry['page_url']) + '">'
                    '<link rel="stylesheet" href="/styles.css"></head><body><main class="detail">'
                    '<a href="/">Library</a><h1>' + esc(entry['title']) + '</h1>'
                    '<p>Machine-extracted reading aid. Verify against the source.</p>'
                    '<p><a href="' + esc(entry['url']) + '">Original source</a> · '
                    '<a href="' + esc(entry['text_url']) + '">Plain text</a></p><p>' + links + '</p>'
                    '<pre class="inline-text">' + esc(text) + '</pre></main></body></html>')
            (pages / (rid + '.html')).write_text(page, encoding='utf-8')
            (out / (rid + '.txt')).write_text(
                'Title: ' + entry['title'] + '\nSource: ' + entry['url'] +
                '\nFinal URL: ' + entry['final_url'] + '\nRelated reports: ' +
                ', '.join(entry['related']) + '\n--- REFERENCE TEXT ---\n' + text,
                encoding='utf-8')
            index.append(entry)
    (public / 'reference-index.json').write_text(json.dumps(index, ensure_ascii=False), encoding='utf-8')
    sitemap = public / 'sitemap.xml'
    if sitemap.exists():
        xml = sitemap.read_text(encoding='utf-8')
        additions = ''.join('<url><loc>' + html.escape(r['page_url']) + '</loc></url>\n' for r in index)
        xml = xml.replace('</urlset>', additions + '</urlset>')
        sitemap.write_text(xml, encoding='utf-8')
    return index
